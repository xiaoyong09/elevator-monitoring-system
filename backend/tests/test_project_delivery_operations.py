"""Timely dispatch, office simulations and operations diagnostics; no real sends."""
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from backend.tests.test_project_access import env,login,OWNER
from backend.tests.test_project_notifications import configure,FakeSender,jobs
from backend.models.alarm import Alarm,AlarmType
from backend.services.database import DatabaseService
from backend.services.project_notifications import ProjectNotificationWorker,WeComSender
from backend.services.project_notification_diagnostics import notification_metrics


def test_urgent_alarm_overtakes_older_offline_queue(env):
    configure(env)
    with env.db._get_connection(write=True) as conn:conn.execute("UPDATE access_notifications SET status='cancelled'")
    env.db.save_alarm(Alarm(id='older-offline',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.OFFLINE))
    with env.db._get_connection(write=True) as conn:
        conn.execute('UPDATE access_notifications SET available_at=? WHERE alarm_id=?',(time.time()-100,'older-offline'))
    env.db.save_alarm(Alarm(id='urgent-trap',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    assert worker.run_once()
    assert sender.calls[0][2]['id']=='urgent-trap'


def test_bounded_workers_send_in_parallel_without_claiming_same_job(env):
    configure(env)
    with env.db._get_connection(write=True) as conn:
        conn.execute('UPDATE access_notifications SET finished_at=?,duration_ms=999',(time.time()-10,))
    release=threading.Event();parallel=threading.Event();lock=threading.Lock()
    active=0;peak=0
    class BlockingSender(FakeSender):
        def send(self,route,binding,alarm):
            nonlocal active,peak
            with lock:
                active+=1;peak=max(peak,active)
                if active==2:parallel.set()
            try:
                assert release.wait(4),'test did not release mock senders'
                return super().send(route,binding,alarm)
            finally:
                with lock:active-=1
    sender=BlockingSender();worker=ProjectNotificationWorker(env.store,sender)
    worker.start();worker.start()  # Repeated startup must not duplicate threads.
    try:
        assert parallel.wait(3)
        assert worker.health()['live_workers']==2
        assert peak==2
        with env.db._get_connection() as conn:
            sending=[dict(r) for r in conn.execute("SELECT * FROM access_notifications WHERE status='sending'")]
        assert len(sending)==2
        assert all(r['finished_at']==0 and r['duration_ms']==0 for r in sending)
        # Slow provider requests must not hold the SQLite write lock: a staff
        # claim can commit before the mock senders are released.
        assert env.store.case_action(env.users['alice'],'alarm-ea','accept','',0)['state']=='accepted'
    finally:
        release.set();worker.stop()
    identities=[(b['provider_user_id'],a['id']) for _,b,a in sender.calls]
    assert len(identities)==len(set(identities))
    assert not any(t.is_alive() for t in worker.threads)


def test_attempt_times_and_platform_acceptance_anchor(env):
    configure(env);worker=ProjectNotificationWorker(env.store,FakeSender())
    while worker.run_once():pass
    accepted=[r for r in jobs(env) if r['status']=='provider_accepted']
    assert accepted
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    data=client.get('/api/access/admin/notifications/'+accepted[0]['id'],headers=headers).json()
    assert data['notification']['platform_latency_ms']>=0
    assert data['notification']['queue_wait_ms']>=0
    assert len(data['attempts'])==1
    attempt=data['attempts'][0]
    assert attempt['finished_at']>=attempt['started_at']>0
    assert attempt['status']=='provider_accepted' and attempt['duration_ms']>=0
    with env.db._get_connection(write=True) as conn:
        # Scheduling time is old, but platform confirmation has just arrived.
        conn.execute("UPDATE access_notifications SET available_at=? WHERE status='provider_accepted'",(time.time()-3600,))
    worker.escalate_unclaimed()
    assert not [r for r in jobs(env) if r['kind']=='escalation']
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET accepted_at=? WHERE status='provider_accepted'",(time.time()-61,))
    worker.escalate_unclaimed()
    assert len([r for r in jobs(env) if r['kind']=='escalation'])==1


def test_late_sender_cannot_overwrite_expired_lease_review(env):
    configure(env);entered=threading.Event();release=threading.Event()
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET status='cancelled' WHERE user_id!=?",(env.users['alice']['id'],))
    class SlowSender(FakeSender):
        def send(self,*args):
            entered.set();assert release.wait(4)
            return super().send(*args)
    sender=SlowSender();worker=ProjectNotificationWorker(env.store,sender)
    with ThreadPoolExecutor(1) as pool:
        pending=pool.submit(worker.run_once)
        try:
            assert entered.wait(2)
            with env.db._get_connection(write=True) as conn:
                conn.execute("UPDATE access_notifications SET lease_until=? WHERE status='sending'",(time.time()-1,))
            assert worker.run_once() is False
        finally:release.set()
        assert pending.result(timeout=2)
    row=next(r for r in jobs(env) if r['user_id']==env.users['alice']['id'])
    assert row['status']=='uncertain' and row['accepted_at']==0
    with env.db._get_connection() as conn:
        assert conn.execute('SELECT status FROM access_notification_attempts').fetchone()[0]=='uncertain'
    assert len(sender.calls)==1


def test_sender_refreshes_once_for_parallel_recipients(monkeypatch):
    monkeypatch.setenv('TEST_WECOM_SECRET','test-secret-not-real')
    counts={'token':0,'send':0};lock=threading.Lock()
    def transport(request):
        with lock:
            if request.url.path.endswith('/gettoken'):counts['token']+=1
            else:counts['send']+=1
        if request.url.path.endswith('/gettoken'):
            return httpx.Response(200,json={'errcode':0,'access_token':'test-token','expires_in':7200})
        return httpx.Response(200,json={'errcode':0,'msgid':'fake-message'})
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(transport)))
    route={'corp_id':'c','agent_id':'1','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'}
    alarm={'id':'a','alarm_type':'trap','elevator_name':'A','location':'A','occurred_at':'now'}
    with ThreadPoolExecutor(4) as pool:
        results=list(pool.map(lambda i:sender.send(route,{'provider_user_id':f'person{i}'},alarm),range(8)))
    sender.close()
    assert all(r['status']=='provider_accepted' for r in results)
    assert counts=={'token':1,'send':8}


def test_project_preflight_is_local_scoped_and_does_not_expose_secret(env,monkeypatch):
    configure(env);secret='unique-test-secret-value-never-display'
    monkeypatch.setenv('TEST_WECOM_SECRET',secret)
    env.app.state.runtime.project_notifications=SimpleNamespace(health=lambda:dict(status='healthy',live_workers=2,worker_count=2))
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    data=client.get(f'/api/access/admin/projects/{env.a}/notification-status',headers=headers).json()
    assert data['ready_for_attempt'] and data['all_recipients_ready']
    assert data['network_verified'] is False
    assert secret not in json.dumps(data)
    assert {r['user_id'] for r in data['recipients']}=={env.users[n]['id'] for n in ('alice','carol','chief')}
    b=client.get(f'/api/access/admin/projects/{env.b}/notification-status',headers=headers).json()
    assert b['ready_for_attempt'] is False
    alice,_=login(env)
    for path in ('notification-status','notifications'):
        assert alice.get(f'/api/access/admin/projects/{env.a}/{path}').status_code==403


def test_project_notification_pagination_never_uses_other_project_limit(env):
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    ids=[];cursor=''
    while True:
        response=client.get(f'/api/access/admin/projects/{env.a}/notifications',headers=headers,params={'limit':1,'before':cursor})
        assert response.status_code==200
        data=response.json();ids.extend(r['id'] for r in data['items'])
        assert all(r['project_id']==env.a for r in data['items'])
        cursor=data['next_cursor']
        if not cursor:break
    assert len(ids)==len(set(ids))==3
    assert len(client.get(f'/api/access/admin/projects/{env.b}/notifications',headers=headers).json()['items'])==1


def test_office_simulation_requires_test_project_and_never_enqueues_push(env):
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    before=len(jobs(env))
    assert client.post(f'/api/access/admin/projects/{env.a}/simulations',headers=headers,json={'alarm_type':'trap'}).status_code==409
    test_project=client.post('/api/access/admin/projects',headers=headers,json={'name':'办公室测试','is_test':True}).json()['id']
    response=client.post(f'/api/access/admin/projects/{test_project}/simulations',headers=headers,json={'alarm_type':'trap'})
    assert response.status_code==200
    identifier=response.json()['alarm_id']
    assert response.json()['notifications_sent'] is False and len(jobs(env))==before
    alarm=env.db.get_alarm(identifier)
    assert env.db.get_elevator(alarm.elevator_id).is_active is False
    assert not env.db.get_elevator(alarm.elevator_id).rtsp_url
    a,a_headers=login(env);b,_=login(env,'bob')
    assert a.get('/api/access/alarms/'+identifier).status_code==404
    env.store.set_membership(env.users['alice']['id'],test_project,'staff',True,True,'owner')
    assert b.get('/api/access/alarms/'+identifier).status_code==404
    assert a.get('/api/access/alarms/'+identifier).json()['is_simulation'] is True
    assert a.post('/api/access/alarms/'+identifier+'/actions',headers=a_headers,json={'action':'accept','version':0}).status_code==200
    # Even an incorrectly injected notification cannot send a simulation.
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE access_notifications SET status='cancelled'")
        conn.execute('''INSERT INTO access_notifications(id,alarm_id,project_id,user_id,available_at)
            VALUES ('injected-test-notification',?,?,?,?)''',(identifier,test_project,env.users['alice']['id'],time.time()))
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    assert worker.run_once() and not sender.calls
    assert next(r for r in jobs(env) if r['id']=='injected-test-notification')['reason']=='office_simulation_no_push'


def test_upgrading_previous_notification_schema_preserves_records(env):
    original=jobs(env)
    columns=('created_at','first_started_at','started_at','finished_at','accepted_at','duration_ms')
    with sqlite3.connect(env.db.db_path) as conn:
        for name in columns:conn.execute('ALTER TABLE access_notifications DROP COLUMN '+name)
    upgraded=DatabaseService(env.db.db_path)
    with upgraded._get_connection() as conn:
        rows=[dict(r) for r in conn.execute('SELECT * FROM access_notifications')]
    assert {r['id'] for r in rows}=={r['id'] for r in original}
    assert all(r['attempts']==0 and r['status']=='queued' for r in rows)
    assert all(notification_metrics(r)['queue_wait_ms'] is None for r in rows)


def test_worker_health_records_error_type_without_exception_credentials(env,monkeypatch):
    worker=ProjectNotificationWorker(env.store,FakeSender(),worker_count=1)
    continued=threading.Event();calls=0
    def step():
        nonlocal calls
        calls+=1
        if calls==1:raise RuntimeError('fake-access-token-do-not-display')
        continued.set();return False
    monkeypatch.setattr(worker,'run_once',step)
    worker.start()
    try:assert continued.wait(2)
    finally:worker.stop()
    health=worker.health()
    assert health['error_count']==1 and health['last_error_type']=='RuntimeError'
    assert 'fake-access-token' not in json.dumps(health)
