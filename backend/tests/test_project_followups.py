"""Follow-up state, manager handovers and delivery consistency, without real sends."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
import httpx
from fastapi.testclient import TestClient

from backend.tests.test_project_access import env,login,OWNER
from backend.tests.test_project_notifications import configure,FakeSender,jobs
from backend.models.alarm import Alarm,AlarmType,AlarmStatus
from backend.models.work_order import WorkOrder,WorkOrderStatus
from backend.services.project_case_operations import transfer_case
from backend.services.project_notifications import ProjectNotificationWorker,WeComSender
from backend.services.project_access import AccessError


def claim(env,arrived=False):
    env.store.case_action(env.users['alice'],'alarm-ea','accept','',0)
    if arrived:env.store.case_action(env.users['alice'],'alarm-ea','arrive','',1)


def detail(client):return client.get('/api/access/alarms/alarm-ea').json()


def test_reminder_exhaustion_has_no_next_reminder_and_requires_manual_attention(env):
    configure(env);worker=ProjectNotificationWorker(env.store,FakeSender())
    while worker.run_once():pass
    with env.db._get_connection(write=True) as conn:
        for name in ('alice','carol','chief'):
            conn.execute('''INSERT INTO access_notifications(id,alarm_id,project_id,user_id,kind,status,available_at,accepted_at)
                VALUES (?,'alarm-ea',?,?,'receipt_reminder:3','provider_accepted',?,?)''',
                ('round3-'+name,env.a,env.users[name]['id'],time.time()-100,time.time()-100))
    client,_=login(env)
    receipt=detail(client)['receipt']
    assert receipt['progress']=='reminder_exhausted' and receipt['needs_manual_attention']
    assert receipt['exhausted_count']==3 and receipt['reminders_active'] is False
    assert receipt['next_reminder_at'] is None
    assert all(r['state']=='reminder_exhausted' for r in receipt['recipients'])


@pytest.mark.parametrize('delivery,progress',[('blocked','delivery_blocked'),('failed','delivery_failed'),('uncertain','delivery_unknown')])
def test_delivery_problem_is_distinct_from_waiting_for_human_confirmation(env,delivery,progress):
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET status=? WHERE alarm_id='alarm-ea'",(delivery,))
    client,_=login(env);receipt=detail(client)['receipt']
    assert receipt['progress']==progress and receipt['needs_manual_attention']
    assert receipt['delivery_issue_count']==3 and receipt['next_reminder_at'] is None
    assert receipt['reminders_active'] is False


def test_waiting_confirmation_exposes_next_due_from_platform_acceptance(env):
    configure(env);worker=ProjectNotificationWorker(env.store,FakeSender())
    while worker.run_once():pass
    client,_=login(env);receipt=detail(client)['receipt']
    assert receipt['progress']=='waiting_confirmation' and receipt['reminders_active']
    assert receipt['next_reminder_at']>time.time()
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET accepted_at=? WHERE alarm_id='alarm-ea'",(time.time()-31,))
    assert detail(client)['receipt']['progress']=='reminder_due'


def test_manager_followups_show_confirmed_unclaimed_and_filter_before_pagination(env):
    configure(env);worker=ProjectNotificationWorker(env.store,FakeSender())
    while worker.run_once():pass
    client,headers=login(env)
    client.post('/api/access/alarms/alarm-ea/confirm-receipt',headers=headers)
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET accepted_at=? WHERE alarm_id='alarm-ea'",(time.time()-61,))
    for index in range(3):
        env.db.save_alarm(Alarm(id=f'general-{index}',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.OFFLINE))
    manager,_=login(env,'chief')
    data=manager.get(f'/api/access/projects/{env.a}/follow-ups',params={'limit':1}).json()
    assert data['items'][0]['id']=='alarm-ea'
    assert set(data['items'][0]['flags'])=={'confirmed_unclaimed','claim_overdue'}
    assert data['counts']['pending']==4
    ids=[];cursor=''
    while True:
        page=manager.get(f'/api/access/projects/{env.a}/follow-ups',params={'priority':'p3','limit':1,'before':cursor}).json()
        ids.extend(item['id'] for item in page['items']);cursor=page['next_cursor']
        if not cursor:break
    assert len(ids)==len(set(ids))==3 and all(i.startswith('general-') for i in ids)


def test_staff_viewer_and_other_project_manager_cannot_read_followups(env):
    for name in ('alice','viewer','bob'):
        client,_=login(env,name)
        assert client.get(f'/api/access/projects/{env.a}/follow-ups').status_code in {403,404}
    chief,_=login(env,'chief')
    assert chief.get(f'/api/access/projects/{env.b}/follow-ups').status_code==404
    assert chief.get(f'/api/access/projects/{env.a}/follow-ups',params={'priority':'unsafe'}).status_code==422
    assert chief.get(f'/api/access/projects/{env.a}/follow-ups',params={'before':'not-a-cursor'}).status_code==422
    assert TestClient(env.app).get(f'/api/access/projects/{env.a}/follow-ups').status_code==401


def test_transfer_is_manager_only_and_target_must_have_current_project_permission(env):
    claim(env)
    alice,ah=login(env);chief,ch=login(env,'chief');bob,bh=login(env,'bob')
    payload={'target_id':env.users['carol']['id'],'note':'交班','version':1}
    assert alice.post('/api/access/alarms/alarm-ea/transfer',headers=ah,json=payload).status_code==403
    assert bob.post('/api/access/alarms/alarm-ea/transfer',headers=bh,json=payload).status_code==404
    assert chief.post('/api/access/alarms/alarm-ea/transfer',json=payload).status_code==403
    for name in ('bob','viewer'):
        assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=ch,json={**payload,'target_id':env.users[name]['id']}).status_code==422
    env.store.change_user(env.users['carol']['id'],active=False,password='',actor='owner')
    assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=ch,json=payload).status_code==422
    candidates=chief.get('/api/access/alarms/alarm-ea/transfer-candidates').json()['items']
    assert {p['id'] for p in candidates}=={env.users[name]['id'] for name in ('alice','chief')}


def test_transfer_requires_reason_version_and_actual_change(env):
    claim(env);chief,headers=login(env,'chief')
    payload={'target_id':env.users['carol']['id'],'note':'值班交接','version':1}
    assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=headers,json={**payload,'note':' '}).status_code==400
    assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=headers,json={**payload,'version':0}).status_code==409
    assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=headers,json={**payload,'target_id':env.users['alice']['id']}).status_code==409


def test_arrived_transfer_requires_new_arrival_and_late_media_order_cannot_revert_it(env):
    stale=env.db.get_alarm('alarm-ea')
    order=WorkOrder(id='handover-order',alarm_id='alarm-ea',elevator_id='ea',elevator_name='A',work_order_type='trap')
    env.db.save_work_order(order);claim(env,arrived=True)
    chief,headers=login(env,'chief')
    response=chief.post('/api/access/alarms/alarm-ea/transfer',headers=headers,json={'target_id':env.users['carol']['id'],'note':'交班，请重新核查现场','version':2})
    assert response.status_code==200 and response.json()['state']=='accepted'
    assert response.json()['notification_queued']
    stale.images=['logs/alarms/late.jpg'];env.db.save_alarm(stale);env.db.save_work_order(order)
    assert env.db.get_alarm('alarm-ea').handler=='carol'
    saved=env.db.get_work_order(order.id)
    assert saved.status==WorkOrderStatus.HANDLING
    transfers=[e for e in saved.timeline if e['type']=='mobile_transfer']
    assert len(transfers)==1 and transfers[0]['target_name']=='carol'
    alice,ah=login(env);carol,ch=login(env,'carol')
    assert alice.post('/api/access/alarms/alarm-ea/actions',headers=ah,json={'action':'arrive','version':3}).status_code==403
    assert carol.post('/api/access/alarms/alarm-ea/actions',headers=ch,json={'action':'resolve','note':'完成','version':3}).status_code==409
    assert carol.post('/api/access/alarms/alarm-ea/actions',headers=ch,json={'action':'arrive','version':3}).status_code==200


def test_concurrent_manager_transfers_one_wins(env):
    claim(env)
    def attempt(name):
        try:return transfer_case(env.store,env.users['chief'],'alarm-ea',env.users[name]['id'],'交接',1)
        except AccessError as exc:return exc.status
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(attempt,['carol','chief']))
    assert sum(isinstance(r,dict) for r in results)==1 and 409 in results
    assert len([r for r in jobs(env) if r['kind'].startswith('case_assignment:')])==1


def test_only_latest_assignment_notification_sends_to_current_claimant(env):
    configure(env);claim(env)
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['carol']['id'],'一次交接',1)
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['chief']['id'],'再次交接',2)
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    assert len(sender.calls)==1
    assert sender.calls[0][1]['provider_user_id']=='chief' and sender.calls[0][2]['notification_kind']=='case_assignment:3'
    previous=next(r for r in jobs(env) if r['kind']=='case_assignment:2')
    assert previous['status']=='cancelled' and previous['reason']=='case_assignment_superseded'


def test_transfer_notification_rechecks_revoked_target_and_new_arrival(env):
    configure(env);claim(env)
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['carol']['id'],'交接',1)
    env.store.remove_membership(env.users['carol']['id'],env.a,'owner')
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    assert not sender.calls
    manager,_=login(env,'chief')
    follow=manager.get(f'/api/access/projects/{env.a}/follow-ups',params={'status':'handling'}).json()['items']
    assert follow[0]['flags']==['claimant_unavailable'] and follow[0]['needs_manual_attention']


def test_transfer_of_simulation_never_enters_message_queue(env):
    project=env.store.create_project('模拟交班','owner',is_test=True)['id']
    for name,role in [('alice','staff'),('carol','staff'),('chief','manager')]:
        env.store.set_membership(env.users[name]['id'],project,role,True,True,'owner')
    identifier=env.store.create_simulation(project,'trap','owner')['alarm_id']
    env.store.case_action(env.users['alice'],identifier,'accept','',0)
    result=transfer_case(env.store,env.users['chief'],identifier,env.users['carol']['id'],'模拟交班',1)
    assert result['notification_queued'] is False
    assert not [r for r in jobs(env) if r['alarm_id']==identifier]


def test_transfer_notice_allows_explicit_off_duty_assignment_but_respects_new_arrival(env):
    configure(env);claim(env)
    env.store.set_membership(env.users['carol']['id'],env.a,'staff',False,True,'owner')
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['carol']['id'],'已电话安排非当班人员接续',1)
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    assert len(sender.calls)==1 and sender.calls[0][1]['provider_user_id']=='carol'
    # A subsequent handover that the assignee already acted on is obsolete.
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['chief']['id'],'主管接续',2)
    env.store.case_action(env.users['chief'],'alarm-ea','arrive','',3)
    while worker.run_once():pass
    assert len(sender.calls)==1
    latest=next(r for r in jobs(env) if r['kind']=='case_assignment:3')
    assert latest['status']=='cancelled' and latest['reason']=='case_assignment_superseded'


def test_transfer_notifications_use_distinct_task_versions_for_provider_dedup(monkeypatch):
    monkeypatch.setenv('TEST_WECOM_SECRET','only-test-secret');payloads=[]
    def transport(request):
        if request.url.path.endswith('gettoken'):return httpx.Response(200,json={'access_token':'fake','expires_in':7200})
        payloads.append(json.loads(request.content));return httpx.Response(200,json={'errcode':0,'msgid':'mock'})
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(transport)))
    route={'corp_id':'c','agent_id':'1','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'}
    alarm={'id':'a','alarm_type':'trap','elevator_name':'A','location':'A','occurred_at':'now'}
    for version in (2,5):
        result=sender.send(route,{'provider_user_id':'carol'},dict(alarm,notification_kind=f'case_assignment:{version}'))
        assert result['status']=='provider_accepted'
    sender.close()
    assert all('任务转派' in item['textcard']['title'] and item['textcard']['btntxt']=='查看转派任务' for item in payloads)
    assert payloads[0]['textcard']['description']!=payloads[1]['textcard']['description']


def test_waiting_and_resolved_tasks_cannot_be_reopened_by_transfer(env):
    chief,headers=login(env,'chief')
    body={'target_id':env.users['carol']['id'],'note':'交接','version':0}
    assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=headers,json=body).status_code==409
    claim(env,arrived=True)
    env.store.case_action(env.users['alice'],'alarm-ea','resolve','已完成现场处置',2)
    assert chief.post('/api/access/alarms/alarm-ea/transfer',headers=headers,json={**body,'version':3}).status_code==409
    assert env.db.get_alarm('alarm-ea').status==AlarmStatus.RESOLVED


def test_blocked_assignment_notice_remains_visible_in_processing_followups(env):
    claim(env)
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['carol']['id'],'人员交接',1)
    worker=ProjectNotificationWorker(env.store,FakeSender())  # No channel configured.
    while worker.run_once():pass
    manager,_=login(env,'chief')
    data=manager.get(f'/api/access/projects/{env.a}/follow-ups',params={'status':'handling'}).json()
    item=data['items'][0]
    assert item['flags']==['assignment_delivery_failed'] and item['needs_manual_attention']
    assert item['claimant_name']=='carol'


def test_target_with_notifications_disabled_needs_manual_contact(env):
    configure(env);claim(env)
    env.store.set_membership(env.users['carol']['id'],env.a,'staff',True,False,'owner')
    transfer_case(env.store,env.users['chief'],'alarm-ea',env.users['carol']['id'],'已另行安排人员接续',1)
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    assert not sender.calls
    chief,_=login(env,'chief')
    item=chief.get(f'/api/access/projects/{env.a}/follow-ups',params={'status':'handling'}).json()['items'][0]
    assert item['flags']==['assignment_delivery_failed'] and item['needs_manual_attention']
