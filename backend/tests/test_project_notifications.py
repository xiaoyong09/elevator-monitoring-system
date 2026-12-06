"""No network, no camera and no voice: exercise the durable notification outbox."""
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.tests.test_project_access import env, OWNER
from backend.models.alarm import Alarm, AlarmType
from backend.services.project_notifications import ProjectNotificationWorker, WeComSender


class FakeSender:
    def __init__(self, result=None):
        self.calls=[]
        self.result=result or dict(status='provider_accepted',message_id='fake-accepted',reason='human_acknowledgement_pending')
    def send(self, route, binding, alarm):
        self.calls.append((route,binding,alarm))
        return dict(self.result)
    def close(self):pass


def configure(env):
    with env.db._get_connection(write=True) as conn:
        conn.execute('INSERT INTO access_notification_routes VALUES (?,1,?,?,?,?)',(env.a,'corp-a','12','TEST_WECOM_SECRET','https://example.com'))
        for name in ('alice','carol','chief'):
            conn.execute('INSERT INTO access_notification_bindings VALUES (?,?,?,?)',(env.users[name]['id'],env.a,'corp-a',name))


def jobs(env):
    with env.db._get_connection() as conn:return [dict(r) for r in conn.execute('SELECT * FROM access_notifications ORDER BY user_id')]


def test_outbox_dedup_scoped_recipients_and_permission_recheck(env):
    configure(env)
    env.db.save_alarm(env.db.get_alarm('alarm-ea'))  # media/voice repeated save
    assert len(jobs(env))==4  # A:alice/carol/chief, B:bob; viewers excluded
    env.store.remove_membership(env.users['carol']['id'],env.a,'owner')
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    assert len(sender.calls)==2
    assert {binding['provider_user_id'] for _,binding,_ in sender.calls}=={'alice','chief'}
    assert all(alarm['id']=='alarm-ea' and route['corp_id']=='corp-a' for route,_,alarm in sender.calls)
    rows=jobs(env)
    assert next(r for r in rows if r['user_id']==env.users['carol']['id'])['status']=='cancelled'
    assert next(r for r in rows if r['user_id']==env.users['bob']['id'])['status']=='blocked'
    # Reconstruct worker as after restart: accepted messages are never replayed.
    assert ProjectNotificationWorker(env.store,sender).run_once() is False
    assert len(sender.calls)==2


def test_claim_cancels_pending_messages_and_escalation(env):
    configure(env);sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    env.store.case_action(env.users['alice'],'alarm-ea','accept','',0)
    while worker.run_once():pass
    assert not sender.calls
    worker.escalate_unclaimed()
    assert all(r['kind']=='initial' for r in jobs(env))


def test_retry_backoff_expired_lease_and_uncertain_are_not_blindly_replayed(env):
    configure(env);sender=FakeSender(dict(status='retry',reason='wecom_token_unavailable'))
    worker=ProjectNotificationWorker(env.store,sender)
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET status='cancelled'")
        conn.execute("UPDATE access_notifications SET status='queued' WHERE user_id=?",(env.users['alice']['id'],))
    assert worker.run_once()
    row=next(r for r in jobs(env) if r['user_id']==env.users['alice']['id'])
    assert row['status']=='retry' and row['attempts']==1 and row['available_at']>time.time()
    assert not worker.run_once()
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET status='sending',lease_until=? WHERE id=?",(time.time()-1,row['id']))
    assert not worker.run_once()
    assert next(r for r in jobs(env) if r['id']==row['id'])['status']=='uncertain'
    assert len(sender.calls)==1
    # Only an explicit administrator action can replay unknown delivery.
    response=TestClient(env.app).post(f"/api/access/admin/notifications/{row['id']}/retry",headers={'X-Operator-Token':OWNER})
    assert response.status_code==200
    sender.result=dict(status='uncertain',reason='wecom_send_response_unknown')
    assert worker.run_once() and not worker.run_once()
    assert len(sender.calls)==2


def test_retry_has_finite_attempts(env):
    configure(env);sender=FakeSender(dict(status='retry',reason='wecom_rate_limited'))
    worker=ProjectNotificationWorker(env.store,sender)
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET status='cancelled'")
        conn.execute("UPDATE access_notifications SET status='queued',attempts=3 WHERE user_id=?",(env.users['alice']['id'],))
    assert worker.run_once()
    row=next(r for r in jobs(env) if r['user_id']==env.users['alice']['id'])
    assert row['status']=='failed' and row['attempts']==4


def test_escalation_only_project_managers_and_only_once(env):
    configure(env);sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    while worker.run_once():pass
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET accepted_at=? WHERE status='provider_accepted'",(time.time()-61,))
    worker.escalate_unclaimed();worker.escalate_unclaimed()
    escalations=[r for r in jobs(env) if r['kind']=='escalation']
    assert len(escalations)==1 and escalations[0]['user_id']==env.users['chief']['id']
    assert worker.run_once()
    assert sender.calls[-1][2]['notification_kind']=='escalation'
    assert env.db.get_alarm('alarm-ea').status.value=='pending'  # not auto-acknowledged


def test_no_recipient_explicit_redispatch_and_no_historical_broadcast(env):
    for name in ('alice','carol','chief'):
        env.store.remove_membership(env.users[name]['id'],env.a,'owner')
    env.db.save_alarm(Alarm(id='new-unassigned',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
    row=next(r for r in jobs(env) if r['alarm_id']=='new-unassigned')
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    assert client.post(f"/api/access/admin/notifications/{row['id']}/retry",headers=headers).status_code==409
    env.store.set_membership(env.users['alice']['id'],env.a,'staff',True,True,'owner')
    assert client.post(f"/api/access/admin/notifications/{row['id']}/retry",headers=headers).status_code==200
    fresh=[r for r in jobs(env) if r['alarm_id']=='new-unassigned']
    assert {r['status'] for r in fresh}=={'redispatched','queued'}
    assert len([r for r in fresh if r['user_id']])==1


def test_real_transport_formats_single_recipient_and_caches_token(monkeypatch):
    monkeypatch.setenv('TEST_WECOM_SECRET','fake-secret')
    seen=[]
    def handle(request):
        seen.append(request)
        if request.url.path.endswith('/gettoken'):
            return httpx.Response(200,json={'errcode':0,'access_token':'fake-token','expires_in':7200})
        data=json.loads(request.content)
        assert data['touser']=='alice' and 'toparty' not in data and 'totag' not in data
        assert data['textcard']['url']=='https://example.com/m?alarm=alarm-a'
        assert '&lt;test&gt;' in data['textcard']['description']
        return httpx.Response(200,json={'errcode':0,'msgid':'fake-msg-id'})
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(handle)))
    route={'corp_id':'corp-a','agent_id':'12','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'}
    alarm={'id':'alarm-a','alarm_type':'trap','elevator_name':'<test>','location':'A','occurred_at':'2026-12-06'}
    for _ in range(2):assert sender.send(route,{'provider_user_id':'alice'},alarm)['status']=='provider_accepted'
    assert len(seen)==3
    sender.close()


@pytest.mark.parametrize('mode,expected',[
    ('invaliduser','failed'),('missing_msgid','uncertain'),('expired','retry'),
    ('rate_limit','retry'),('timeout','uncertain'),('token_timeout','retry'),('missing_secret','blocked'),
])
def test_transport_failure_classification_does_not_confuse_acceptance(monkeypatch,mode,expected):
    monkeypatch.setenv('TEST_WECOM_SECRET','fake-secret')
    if mode=='missing_secret':monkeypatch.delenv('TEST_WECOM_SECRET')
    def handle(request):
        if request.url.path.endswith('/gettoken'):
            if mode=='token_timeout':raise httpx.ReadTimeout('mock',request=request)
            return httpx.Response(200,json={'errcode':0,'access_token':'fake-token'})
        if mode=='timeout':raise httpx.ReadTimeout('mock',request=request)
        body={'errcode':0,'msgid':'fake'}
        if mode=='invaliduser':body['invaliduser']='alice'
        if mode=='missing_msgid':body.pop('msgid')
        if mode=='expired':body['errcode']=42001
        if mode=='rate_limit':body['errcode']=45009
        return httpx.Response(200,json=body)
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(handle)))
    result=sender.send({'corp_id':'c','agent_id':'1','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'},
        {'provider_user_id':'alice'}, {'id':'a','alarm_type':'trap','elevator_name':'A','location':'A','occurred_at':'now'})
    assert result['status']==expected
    sender.close()


@pytest.mark.parametrize('recipient',['@all','@ALL','alice|bob',''])
def test_sender_rejects_broadcast_and_multiple_recipient_injection(monkeypatch,recipient):
    monkeypatch.setenv('TEST_WECOM_SECRET','fake-secret')
    def handle(_request):raise AssertionError('invalid recipient must not reach transport')
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(handle)))
    result=sender.send({'corp_id':'c','agent_id':'1','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'},
        {'provider_user_id':recipient},{})
    assert result['status']=='failed' and result['reason']=='wecom_recipient_rejected'
    sender.close()
