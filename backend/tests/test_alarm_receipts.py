"""Human acknowledgement, project policy and repeat reminders use real SQLite."""
import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.tests.test_project_access import env,login,OWNER
from backend.tests.test_project_notifications import configure,FakeSender,jobs
from backend.models.alarm import Alarm,AlarmType,AlarmLevel,AlarmStatus
from backend.services.alarm_receipts import DEFAULT_RULES,schedule_receipt_reminders,alarm_priority
from backend.services.project_notifications import ProjectNotificationWorker,WeComSender
from backend.services.database import DatabaseService


def deliver(env):
    configure(env);sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    return worker,sender


def expire(env,kind='initial',seconds=400):
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET accepted_at=? WHERE alarm_id='alarm-ea' AND kind=? AND status='provider_accepted'",(time.time()-seconds,kind))


def reminders(env):return [r for r in jobs(env) if r['kind'].startswith('receipt_reminder:')]


def test_multiple_project_recipients_confirm_without_changing_alarm_or_case(env):
    worker,sender=deliver(env)
    assert {binding['provider_user_id'] for _,binding,_ in sender.calls}=={'alice','carol','chief'}
    client,headers=login(env)
    response=client.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=headers,json={'actor_name':'forged'})
    assert response.status_code==200
    data=response.json();assert data['complete'] and data['my_confirmed']
    assert data['confirmations'][0]['actor_name']=='alice'
    stamp=data['confirmations'][0]['confirmed_at']
    repeated=client.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=headers).json()
    assert len(repeated['confirmations'])==1 and repeated['confirmations'][0]['confirmed_at']==stamp
    assert env.db.get_alarm('alarm-ea').status==AlarmStatus.PENDING
    with env.db._get_connection() as conn:
        assert conn.execute('SELECT COUNT(*) FROM access_cases').fetchone()[0]==0
    expire(env);schedule_receipt_reminders(env.store)
    assert not reminders(env)
    # Confirming receipt does not suppress the separate unclaimed escalation.
    worker.escalate_unclaimed()
    assert len([r for r in jobs(env) if r['kind']=='escalation'])==1


def test_confirmation_is_scoped_csrf_protected_and_denied_to_viewer(env):
    alice,a_headers=login(env);bob,b_headers=login(env,'bob');viewer,v_headers=login(env,'viewer')
    assert alice.post('/api/access/alarms/alarm-ea/confirm-receipt').status_code==403
    assert bob.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=b_headers).status_code==404
    assert viewer.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=v_headers).status_code==403
    assert alice.post('/api/access/alarms/alarm-ea/confirm-receipt',headers={**a_headers,'Origin':'https://evil.example'}).status_code==403
    env.store.remove_membership(env.users['alice']['id'],env.a,'owner')
    assert alice.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=a_headers).status_code==404


def test_any_confirmation_cancels_queued_reminders_but_initial_recipients_remain(env):
    worker,sender=deliver(env);expire(env)
    schedule_receipt_reminders(env.store)
    assert len(reminders(env))==3
    alice,headers=login(env)
    assert alice.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=headers).json()['complete']
    assert all(r['status']=='cancelled' and r['reason']=='receipt_confirmed' for r in reminders(env))
    assert not worker.run_once()
    assert len(sender.calls)==3
    assert all(r['status']=='provider_accepted' for r in jobs(env) if r['project_id']==env.a and r['kind']=='initial')


def test_all_policy_reminds_only_unconfirmed_people(env):
    client=TestClient(env.app);owner={'X-Operator-Token':OWNER}
    assert client.put(f'/api/access/admin/projects/{env.a}/notification-policy',headers=owner,json={'ack_mode':'all','rules':DEFAULT_RULES}).status_code==200
    env.db.save_alarm(Alarm(id='all-case',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
    worker,sender=deliver(env)
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET accepted_at=? WHERE alarm_id='all-case'",(time.time()-31,))
    alice,a_headers=login(env)
    data=alice.post('/api/access/alarms/all-case/confirm-receipt',headers=a_headers).json()
    assert data['ack_mode']=='all' and not data['complete']
    schedule_receipt_reminders(env.store)
    r=[row for row in reminders(env) if row['alarm_id']=='all-case']
    assert {row['user_id'] for row in r}=={env.users[n]['id'] for n in ('carol','chief')}
    for name in ('carol','chief'):
        client,headers=login(env,name)
        data=client.post('/api/access/alarms/all-case/confirm-receipt',headers=headers).json()
    assert data['complete'] and data['confirmed_count']==3
    assert all(row['status']=='cancelled' for row in reminders(env) if row['alarm_id']=='all-case')


def test_timeouts_repeat_intervals_limits_and_restart_dedup(env):
    worker,sender=deliver(env)
    expire(env,seconds=29);schedule_receipt_reminders(env.store)
    assert not reminders(env)
    expire(env,seconds=31)
    # A restart and two schedulers must not create duplicate rounds.
    other=DatabaseService(env.db.db_path).project_access
    with ThreadPoolExecutor(2) as pool:list(pool.map(schedule_receipt_reminders,[env.store,other]))
    assert len(reminders(env))==3
    schedule_receipt_reminders(env.store);assert len(reminders(env))==3
    while worker.run_once():pass
    schedule_receipt_reminders(env.store);assert len(reminders(env))==3
    for round_number in (1,2,3):
        expire(env,kind=f'receipt_reminder:{round_number}',seconds=61)
        schedule_receipt_reminders(env.store)
        while worker.run_once():pass
    rounds=[r['kind'] for r in reminders(env)]
    assert len(rounds)==9 and set(rounds)=={'receipt_reminder:1','receipt_reminder:2','receipt_reminder:3'}
    assert env.db.get_alarm('alarm-ea').status==AlarmStatus.PENDING


def test_unknown_sending_result_is_not_replayed_as_next_human_reminder(env):
    worker,sender=deliver(env);expire(env);schedule_receipt_reminders(env.store)
    sender.result=dict(status='uncertain',reason='wecom_send_response_unknown')
    while worker.run_once():pass
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET available_at=? WHERE kind LIKE 'receipt_reminder:%'",(time.time()-3600,))
    schedule_receipt_reminders(env.store)
    assert len(reminders(env))==3 and all(r['status']=='uncertain' for r in reminders(env))


def test_accept_confirms_receipt_and_late_media_cannot_undo_it(env):
    alarm=env.db.get_alarm('alarm-ea')
    env.store.case_action(env.users['alice'],'alarm-ea','accept','',0)
    alarm.images=['logs/alarms/late.jpg'];env.db.save_alarm(alarm)
    client,_=login(env)
    detail=client.get('/api/access/alarms/alarm-ea').json()
    assert detail['receipt']['my_confirmed'] and detail['receipt']['confirmations'][0]['source']=='accept'
    assert detail['case_state']=='accepted'


def test_recipients_removed_before_retry_are_not_notified(env):
    worker,sender=deliver(env);expire(env);schedule_receipt_reminders(env.store)
    env.store.remove_membership(env.users['alice']['id'],env.a,'owner')
    while worker.run_once():pass
    assert len(sender.calls)==5  # three initial plus two remaining recipients
    revoked=next(r for r in reminders(env) if r['user_id']==env.users['alice']['id'])
    assert revoked['status']=='cancelled'


def test_rules_apply_to_new_alarms_and_old_alarms_keep_their_snapshot(env):
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    body={'ack_mode':'all','rules':copy.deepcopy(DEFAULT_RULES)}
    body['rules']['p1']['ack_timeout_seconds']=45
    assert client.put(f'/api/access/admin/projects/{env.a}/notification-policy',headers=headers,json=body).json()['applies_to_new_alarms']
    env.db.save_alarm(Alarm(id='new-rules',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
    alice,_=login(env)
    assert alice.get('/api/access/alarms/alarm-ea').json()['receipt']['ack_mode']=='any'
    new=alice.get('/api/access/alarms/new-rules').json()['receipt']
    assert new['ack_mode']=='all' and new['ack_timeout_seconds']==45
    assert client.get(f'/api/access/admin/projects/{env.b}/notification-policy',headers=headers).json()['ack_mode']=='any'


@pytest.mark.parametrize('payload',[
    {'ack_mode':'invalid','rules':DEFAULT_RULES}, {'ack_mode':'any','rules':{}},
    {'ack_mode':'any','rules':{**DEFAULT_RULES,'p1':{'ack_timeout_seconds':1,'repeat_interval_seconds':60,'max_repeats':3}}},
    {'ack_mode':'any','rules':{**DEFAULT_RULES,'p1':{'ack_timeout_seconds':30,'repeat_interval_seconds':60,'max_repeats':999}}},
])
def test_invalid_policies_are_rejected(env,payload):
    response=TestClient(env.app).put(f'/api/access/admin/projects/{env.a}/notification-policy',headers={'X-Operator-Token':OWNER},json=payload)
    assert response.status_code==422


def test_priority_mapping_and_h5_labels(env):
    assert alarm_priority('trap','warning')=='p1'
    assert alarm_priority('other','emergency')=='p1'
    assert alarm_priority('door_cycle','warning')=='p2'
    assert alarm_priority('offline','warning')=='p3'
    env.db.save_alarm(Alarm(id='important-door',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.DOOR_BLOCK))
    env.db.save_alarm(Alarm(id='general-offline',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.OFFLINE))
    client,_=login(env)
    items=client.get(f'/api/access/projects/{env.a}/alarms').json()['items']
    assert {r['id']:r['priority'] for r in items}=={'alarm-ea':'p1','important-door':'p2','general-offline':'p3'}


def test_message_priority_and_distinct_rounds_are_visible_for_provider_dedup(monkeypatch):
    monkeypatch.setenv('TEST_WECOM_SECRET','fake-test-only');payloads=[]
    def transport(request):
        if request.url.path.endswith('gettoken'):return httpx.Response(200,json={'access_token':'fake-token','expires_in':7200})
        payloads.append(json.loads(request.content));return httpx.Response(200,json={'errcode':0,'msgid':'fake'})
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(transport)))
    route={'corp_id':'c','agent_id':'1','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'}
    alarm={'id':'a','alarm_type':'trap','elevator_name':'A','location':'A','occurred_at':'now'}
    for kind in ('initial','receipt_reminder:1','receipt_reminder:2'):
        assert sender.send(route,{'provider_user_id':'alice'},dict(alarm,notification_kind=kind))['status']=='provider_accepted'
    sender.close()
    assert all('P1紧急' in p['textcard']['title'] for p in payloads)
    assert len({json.dumps(p,sort_keys=True) for p in payloads})==3
    assert payloads[0]['textcard']['btntxt']=='查看并确认'


def test_acknowledged_old_candidates_do_not_starve_new_unconfirmed_alarm(env):
    worker,_=deliver(env)
    # Populate more than one scheduler page with acknowledged alarms.
    for i in range(105):
        identifier=f'old-ack-{i}'
        env.db.save_alarm(Alarm(id=identifier,elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
        with env.db._get_connection(write=True) as conn:
            conn.execute('INSERT INTO access_alarm_receipts VALUES (?,?,?,?,?)',(identifier,env.users['alice']['id'],'alice',time.time(),'button'))
            conn.execute("UPDATE access_notifications SET status='provider_accepted',accepted_at=? WHERE alarm_id=?",(time.time()-100,identifier))
    expire(env);schedule_receipt_reminders(env.store)
    assert len(reminders(env))==3 and all(r['alarm_id']=='alarm-ea' for r in reminders(env))


def test_all_policy_simulation_can_collect_receipts_without_sending_messages(env):
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    project=client.post('/api/access/admin/projects',headers=headers,json={'name':'Office','is_test':True}).json()['id']
    for name in ('alice','carol'):
        env.store.set_membership(env.users[name]['id'],project,'staff',True,True,'owner')
    client.put(f'/api/access/admin/projects/{project}/notification-policy',headers=headers,json={'ack_mode':'all','rules':DEFAULT_RULES})
    before=len(jobs(env))
    alarm_id=client.post(f'/api/access/admin/projects/{project}/simulations',headers=headers,json={'alarm_type':'trap'}).json()['alarm_id']
    a,ah=login(env);c,ch=login(env,'carol')
    first=a.post(f'/api/access/alarms/{alarm_id}/confirm-receipt',headers=ah).json()
    assert first['required_count']==2 and not first['complete']
    assert first['reminders_active'] is False
    final=c.post(f'/api/access/alarms/{alarm_id}/confirm-receipt',headers=ch).json()
    assert final['complete'] and len(jobs(env))==before


def test_receipt_history_survives_database_restart(env):
    client,headers=login(env)
    client.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=headers)
    env.app.state.runtime.db_service=DatabaseService(env.db.db_path)
    data=client.get('/api/access/alarms/alarm-ea').json()['receipt']
    assert data['my_confirmed'] and data['confirmations'][0]['actor_name']=='alice'


def test_legacy_records_and_disabled_reminders_do_not_claim_active_reminders(env):
    client,_=login(env)
    with env.db._get_connection(write=True) as conn:
        conn.execute("DELETE FROM access_alarm_response_rules WHERE alarm_id='alarm-ea'")
    legacy=client.get('/api/access/alarms/alarm-ea').json()['receipt']
    assert legacy['rule_snapshotted'] is False and legacy['reminders_active'] is False
    env.db.save_alarm(Alarm(id='no-reminders',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_alarm_response_rules SET max_repeats=0 WHERE alarm_id='no-reminders'")
    disabled=client.get('/api/access/alarms/no-reminders').json()['receipt']
    assert disabled['rule_snapshotted'] and disabled['reminders_active'] is False
