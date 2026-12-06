"""Project isolation and mobile dispositions against a real temporary database."""
import copy
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

from backend.api.project_access import router
from backend.api.auth import router as auth_router
from backend.models.alarm import Alarm, AlarmType, AlarmStatus
from backend.models.elevator import Elevator
from backend.models.work_order import WorkOrder, WorkOrderStatus
from backend.runtime_context import RuntimeContext, bind_runtime
from backend.services.database import DatabaseService
from backend.services.project_access import AccessError, check_password
from backend.services.project_access_guard import ProjectAccessGuard, SESSION_COOKIE

PASSWORD = 'test-only-passphrase-42'
OWNER = 'test-owner-never-production'


@pytest.fixture
def env(tmp_path):
    db = DatabaseService(str(tmp_path/'data/elevator.db'))
    store = db.project_access
    a = store.create_project('A项目', 'owner')['id']
    b = store.create_project('B项目', 'owner')['id']
    users = {}
    for name, project, role in [('alice', a, 'staff'), ('bob', b, 'staff'), ('carol', a, 'staff'), ('chief', a, 'manager'), ('viewer', a, 'viewer')]:
        user = store.create_user(name, name, PASSWORD, False, 'owner')
        store.set_membership(user['id'], project, role, True, True, 'owner')
        users[name] = user
    for identifier, project in [('ea', a), ('eb', b)]:
        db.save_elevator(Elevator(id=identifier, name=identifier+'电梯', camera_ip='camera-private', rtsp_url='rtsp://secret'))
        store.assign_elevator(identifier, project, 'owner')
        db.save_alarm(Alarm(id='alarm-'+identifier, elevator_id=identifier, elevator_name=identifier+'电梯', alarm_type=AlarmType.TRAP))
    app = FastAPI()
    bind_runtime(app, RuntimeContext(db_service=db, system_config=SimpleNamespace(auth_enabled=True, operator_token=OWNER)))
    app.add_middleware(ProjectAccessGuard)
    app.include_router(router)
    app.include_router(auth_router)

    @app.get('/api/legacy')
    def legacy(): return {'private': 'cross-project data'}

    @app.websocket('/ws/alarms')
    async def socket(ws: WebSocket):
        await ws.accept()
        while True:
            await ws.receive_text()
            await ws.send_json({'private': 'cross-project data'})

    return SimpleNamespace(db=db, store=store, a=a, b=b, users=users, app=app, root=tmp_path)


def login(env, username='alice', remote='testclient'):
    client = TestClient(env.app, client=(remote,50000))
    response = client.post('/api/access/login', json={'username':username, 'password':PASSWORD})
    assert response.status_code == 200, response.text
    return client, {'X-Staff-CSRF':response.json()['csrf_token']}


def test_two_projects_scope_lists_counts_details_and_legacy_endpoints(env):
    client, headers = login(env)
    me = client.get('/api/access/me').json()
    assert [p['id'] for p in me['projects']] == [env.a]
    data = client.get(f'/api/access/projects/{env.a}/alarms').json()
    assert [r['id'] for r in data['items']] == ['alarm-ea']
    assert data['counts'] == {'pending':1}
    devices = client.get(f'/api/access/projects/{env.a}/elevators').json()['items']
    assert len(devices) == 1 and 'rtsp_url' not in devices[0] and 'camera_ip' not in devices[0]
    for path in [f'/api/access/projects/{env.b}/alarms', f'/api/access/projects/{env.b}/elevators',
                 f'/api/access/projects/{env.b}/notifications', '/api/access/alarms/alarm-eb',
                 '/api/access/alarms/alarm-eb/images/0', '/api/access/alarms/alarm-eb/video']:
        assert client.get(path).status_code == 404, path
    assert client.get('/api/legacy').status_code == 403
    assert TestClient(env.app).get('/api/legacy').status_code == 401
    assert client.get('/api/access/admin').status_code == 403
    assert client.get('/api/access/alarms/alarm-ea').headers['cache-control'] == 'no-store'
    response = client.post('/api/access/alarms/alarm-eb/actions', json={'action':'accept','version':0}, headers=headers)
    assert response.status_code == 404


def test_media_authorization_path_containment_and_private_cache(env):
    folder = env.root/'logs/alarms'; folder.mkdir(parents=True)
    (folder/'evidence.jpg').write_bytes(b'test image')
    (folder/'event.mp4').write_bytes(b'test movie')
    alarm = env.db.get_alarm('alarm-ea')
    alarm.images = ['logs/alarms/evidence.jpg', '../../outside.jpg']
    alarm.extra_data = {'event_video':{'success':True,'path':'logs/alarms/event.mp4','secret':'omit'}}
    env.db.save_alarm(alarm)
    client, _ = login(env)
    response = client.get('/api/access/alarms/alarm-ea/images/0')
    assert response.content == b'test image'
    assert 'no-store' in response.headers['cache-control']
    assert client.get('/api/access/alarms/alarm-ea/images/1').status_code == 404
    assert client.get('/api/access/alarms/alarm-ea/video').content == b'test movie'
    assert 'secret' not in client.get('/api/access/alarms/alarm-ea').json()['video']
    env.store.remove_membership(env.users['alice']['id'],env.a,'owner')
    assert client.get('/api/access/alarms/alarm-ea/images/0').status_code == 404


def test_sessions_cookie_csrf_origin_logout_and_password_reset(env):
    client, headers = login(env)
    assert 'HttpOnly' in str(client.cookies) or client.cookies.get(SESSION_COOKIE)
    raw = client.cookies.get(SESSION_COOKIE)
    with env.db._get_connection() as conn:
        session = conn.execute('SELECT * FROM access_sessions').fetchone()
        user = conn.execute('SELECT * FROM access_users WHERE username="alice"').fetchone()
    assert session['token_hash'] != raw
    assert user['password_hash'] != PASSWORD and check_password(PASSWORD,user['password_hash'])
    body = {'action':'accept','version':0}
    assert client.post('/api/access/alarms/alarm-ea/actions',json=body).status_code == 403
    assert client.post('/api/access/alarms/alarm-ea/actions',json=body,headers={**headers,'Origin':'https://evil.example'}).status_code == 403
    csrf = client.get('/api/access/me').json()['csrf_token']
    assert csrf == headers['X-Staff-CSRF']  # Reloading another tab preserves nonce.
    assert client.post('/api/access/logout',headers=headers).status_code == 200
    assert client.get('/api/access/me').status_code == 401
    client, _ = login(env)
    env.store.change_user(env.users['alice']['id'],active=True,password=PASSWORD+'new',actor='owner')
    assert client.get('/api/access/me').status_code == 401
    assert client.post('/api/access/login',json={'username':'alice','password':PASSWORD}).status_code == 401
    secure = TestClient(env.app,base_url='https://testserver').post('/api/access/login',json={'username':'bob','password':PASSWORD})
    assert all('Secure' in c for c in secure.headers.get_list('set-cookie'))
    assert 'HttpOnly' in secure.headers.get_list('set-cookie')[0]


def test_login_rate_limit_and_disabled_account(env):
    client = TestClient(env.app)
    for _ in range(8):
        assert client.post('/api/access/login',json={'username':'alice','password':'wrong'}).status_code == 401
    assert client.post('/api/access/login',json={'username':'alice','password':PASSWORD}).status_code == 429
    client, _ = login(env,'bob',remote='another-client')
    env.store.change_user(env.users['bob']['id'],active=False,password='',actor='owner')
    assert client.get('/api/access/me').status_code == 401


def test_viewer_cannot_claim_and_revocation_is_immediate(env):
    client, headers = login(env,'viewer')
    assert client.get('/api/access/alarms/alarm-ea').status_code == 200
    assert client.post('/api/access/alarms/alarm-ea/actions',json={'action':'accept','version':0},headers=headers).status_code == 403
    env.store.remove_membership(env.users['viewer']['id'],env.a,'owner')
    assert client.get('/api/access/alarms/alarm-ea').status_code == 404
    assert client.get('/api/access/me').json()['projects'] == []


def test_atomic_claim_workflow_and_stale_callback_preservation(env):
    stale = copy.deepcopy(env.db.get_alarm('alarm-ea'))
    order = WorkOrder(id='order-a',alarm_id=stale.id,elevator_id='ea',elevator_name='A',work_order_type='trap')
    env.db.save_work_order(order)
    def attempt(name):
        try:return env.store.case_action(env.users[name],stale.id,'accept','',0)
        except AccessError as exc:return exc.status
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt,['alice','carol']))
    assert sum(isinstance(r,dict) for r in results) == 1
    assert 409 in results
    winner = next(r['claimant_id'] for r in results if isinstance(r,dict))
    user = next(u for u in env.users.values() if u['id']==winner)
    loser = env.users['alice' if user['username']=='carol' else 'carol']
    with pytest.raises(AccessError,match='case_claimed_by_other'):
        env.store.case_action(loser,stale.id,'arrive','',1)
    env.store.case_action(user,stale.id,'arrive','已到现场',1)
    with pytest.raises(AccessError,match='resolution_note_required'):
        env.store.case_action(user,stale.id,'resolve',' ',2)
    env.store.case_action(user,stale.id,'resolve','已确认人员安全并检查设备',2)
    with pytest.raises(AccessError,match='manager_review_required'):
        env.store.case_action(user,stale.id,'close','复核',3)
    env.store.case_action(env.users['chief'],stale.id,'close','主管复核完成',3)
    stale.images=['logs/alarms/new.jpg'];stale.extra_data={'voice':{'accepted':True}}
    env.db.save_alarm(stale)
    env.db.save_work_order(order)  # old object saved by asynchronous notifier
    saved=env.db.get_alarm(stale.id)
    assert saved.status==AlarmStatus.CLOSED and saved.resolved_at and saved.images==stale.images
    stored_order=env.db.get_work_order(order.id)
    assert stored_order.status==WorkOrderStatus.CLOSED and stored_order.resolved_at
    assert [e['type'] for e in stored_order.timeline]==['mobile_accept','mobile_arrive','mobile_resolve','mobile_close']
    assert saved.handler=='chief' and saved.handle_note=='主管复核完成'
    with pytest.raises(AccessError):env.store.case_action(user,stale.id,'accept','',4)


def test_historical_alarm_ownership_does_not_move(env):
    env.store.assign_elevator('ea',env.b,'owner')
    env.db.save_elevator(env.db.get_elevator('ea'))  # core REPLACE keeps mapping
    env.db.save_alarm(env.db.get_alarm('alarm-ea'))
    env.db.save_alarm(Alarm(id='new-alarm',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP))
    a,_=login(env,'alice');b,_=login(env,'bob')
    assert a.get('/api/access/alarms/alarm-ea').status_code==200
    assert b.get('/api/access/alarms/alarm-ea').status_code==404
    assert a.get('/api/access/alarms/new-alarm').status_code==404
    assert b.get('/api/access/alarms/new-alarm').status_code==200


def test_same_timestamp_pagination_and_my_tasks(env):
    stamp=datetime(2026,12,6,8,0,0)
    for index in range(6):env.db.save_alarm(Alarm(id=f'page-{index}',elevator_id='ea',elevator_name='A',alarm_type=AlarmType.TRAP,occurred_at=stamp))
    client,headers=login(env)
    cursor='';identifiers=[]
    while True:
        data=client.get(f'/api/access/projects/{env.a}/alarms',params={'before':cursor,'limit':2}).json()
        identifiers.extend(r['id'] for r in data['items']);cursor=data['next_cursor']
        if not cursor:break
    assert len(identifiers)==len(set(identifiers))==7
    client.post('/api/access/alarms/page-1/actions',json={'action':'accept','version':0},headers=headers)
    data=client.get(f'/api/access/projects/{env.a}/alarms',params={'mine':True}).json()
    assert [r['id'] for r in data['items']]==['page-1']


def test_websocket_rejects_staff_and_rechecks_preexisting_sessions(env):
    from starlette.websockets import WebSocketDisconnect
    client,_=login(env)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect('/ws/alarms'):pass
    owner=TestClient(env.app)
    assert owner.post('/api/auth/login',json={'operator_token':OWNER}).status_code==200
    with owner.websocket_connect('/ws/alarms') as ws:
        ws.send_text('ping');assert ws.receive_json()['private']
        token=owner.cookies.get(SESSION_COOKIE)
        env.store.logout(token)
        ws.send_text('ping')
        with pytest.raises(WebSocketDisconnect):ws.receive_json()


def test_enrollment_closes_sockets_opened_before_isolation(tmp_path):
    from starlette.websockets import WebSocketDisconnect
    db=DatabaseService(str(tmp_path/'new.db'));app=FastAPI()
    bind_runtime(app,RuntimeContext(db_service=db,system_config=SimpleNamespace(operator_token=OWNER,auth_enabled=True)))
    app.add_middleware(ProjectAccessGuard)
    @app.websocket('/ws/alarms')
    async def socket(ws:WebSocket):
        await ws.accept()
        while True:
            await ws.receive_text();await ws.send_json({'secret':'legacy'})
    with TestClient(app).websocket_connect('/ws/alarms') as ws:
        ws.send_text('ping');assert ws.receive_json()['secret']=='legacy'
        db.project_access.create_user('newuser','new',PASSWORD,False,'owner')
        ws.send_text('ping')
        with pytest.raises(WebSocketDisconnect):ws.receive_json()


def test_migration_backs_up_and_preserves_history_without_notification(tmp_path):
    path=tmp_path/'data/old.db';db=DatabaseService(str(path))
    db.save_elevator(Elevator(id='legacy',name='old',rtsp_url='rtsp://retain'))
    db.save_alarm(Alarm(id='old-alarm',elevator_id='legacy',elevator_name='old',alarm_type=AlarmType.TRAP))
    db.save_work_order(WorkOrder(id='old-order',alarm_id='old-alarm',elevator_id='legacy',elevator_name='old',work_order_type='trap'))
    with sqlite3.connect(path) as conn:
        names=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'access_%'")]
        for name in names:conn.execute('DROP TABLE '+name)
    upgraded=DatabaseService(str(path))
    assert upgraded.get_elevator('legacy').rtsp_url=='rtsp://retain'
    assert upgraded.get_alarm('old-alarm') and upgraded.get_work_order('old-order')
    assert len(list((path.parent/'backups').glob('before-project-access-*.sqlite3')))==1
    with upgraded._get_connection() as conn:
        assert conn.execute('SELECT project_id FROM access_alarm_projects').fetchone()[0]=='default'
        assert conn.execute('SELECT COUNT(*) FROM access_notifications').fetchone()[0]==0
    DatabaseService(str(path))
    assert len(list((path.parent/'backups').glob('*.sqlite3')))==1


def test_admin_requires_bootstrap_and_does_not_expose_hashes(env):
    client=TestClient(env.app)
    headers={'X-Operator-Token':OWNER}
    data=client.get('/api/access/admin',headers=headers).json()
    assert 'password_hash' not in json.dumps(data)
    assert 'token_hash' not in json.dumps(data)
    env.app.state.runtime.system_config.auth_enabled=False
    assert client.post('/api/access/admin/users',headers=headers,json={'username':'new','display_name':'new','password':PASSWORD}).status_code==409


def test_binding_cannot_replace_another_employee_and_route_validates_public_https(env):
    client=TestClient(env.app);headers={'X-Operator-Token':OWNER}
    path=f'/api/access/admin/projects/{env.a}/notification-bindings'
    binding={'user_id':env.users['alice']['id'],'corp_id':'corp','provider_user_id':'alice'}
    assert client.put(path,json=binding,headers=headers).status_code==200
    assert client.put(path,json={**binding,'provider_user_id':'@all'},headers=headers).status_code==422
    assert client.put(path,json={**binding,'user_id':env.users['carol']['id']},headers=headers).status_code==409
    route={'corp_id':'corp','agent_id':'12','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'}
    for url in ['http://example.com','https://127.0.0.1','https://example.com?token=secret','https://user:pass@example.com']:
        assert client.put(f'/api/access/admin/projects/{env.a}/notification-route',headers=headers,json={**route,'public_base_url':url}).status_code==422
    assert client.put(f'/api/access/admin/projects/{env.a}/notification-route',headers=headers,json=route).json()['secret_value_stored'] is False


def test_mobile_disposition_cannot_be_overridden_via_desktop(env):
    env.store.case_action(env.users['alice'],'alarm-ea','accept','',0)
    client=TestClient(env.app)
    for action in ('start-handle','resolve','close'):
        response=client.post(f'/api/alarms/alarm-ea/{action}',headers={'X-Operator-Token':OWNER},json={})
        assert response.status_code==409
    assert env.db.get_alarm('alarm-ea').status==AlarmStatus.HANDLING


def test_project_isolation_cannot_disable_admin_bootstrap(env):
    from backend.api.config import router as config_router
    env.app.include_router(config_router)
    client=TestClient(env.app)
    for payload in ({'auth_enabled':False},{'operator_token':''},{'operator_token':'   '}):
        response=client.put('/api/config',headers={'X-Operator-Token':OWNER},json=payload)
        assert response.status_code==409
    assert env.app.state.runtime.system_config.auth_enabled is True
    assert env.app.state.runtime.system_config.operator_token==OWNER


def test_cookie_admin_cannot_write_legacy_routes_without_csrf(env):
    client=TestClient(env.app)
    client.post('/api/auth/login',json={'operator_token':OWNER})
    response=client.post('/api/legacy',headers={'Origin':'https://evil.example'})
    assert response.status_code==403
    assert response.json()['detail']=='staff_csrf_required'


def test_action_actor_comes_from_session_not_request_body(env):
    client,headers=login(env)
    response=client.post('/api/access/alarms/alarm-ea/actions',headers=headers,
        json={'action':'accept','version':0,'actor_id':env.users['chief']['id'],'actor_name':'forged'})
    assert response.status_code==200
    event=response.json()['timeline'][-1]
    assert event['actor_id']==env.users['alice']['id'] and event['actor_name']=='alice'


def test_enrollment_sets_owner_cookie_for_upgraded_desktop(env):
    client=TestClient(env.app)
    response=client.post('/api/access/admin/users',headers={'X-Operator-Token':OWNER},
        json={'username':'enrolled','display_name':'new staff','password':PASSWORD})
    assert response.status_code==200
    assert client.cookies.get(SESSION_COOKIE)
    assert client.get('/api/access/me').json()['user']['id']=='__owner__'
    with client.websocket_connect('/ws/alarms') as ws:
        ws.send_text('ping');assert ws.receive_json()['private']


def test_closed_legacy_work_order_is_never_reopened_by_mobile_claim(env):
    order=WorkOrder(id='legacy-closed',alarm_id='alarm-ea',elevator_id='ea',elevator_name='A',work_order_type='trap',status=WorkOrderStatus.CLOSED)
    env.db.save_work_order(order)
    client,headers=login(env)
    response=client.post('/api/access/alarms/alarm-ea/actions',headers=headers,json={'action':'accept','version':0})
    assert response.status_code==409
    assert env.db.get_work_order(order.id).status==WorkOrderStatus.CLOSED
