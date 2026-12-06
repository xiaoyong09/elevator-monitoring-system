"""Project ownership, staff identities and atomic mobile case handling.

This schema lives alongside the original tables. Historical alarm ownership is
snapshotted once, so moving an elevator never moves its historical evidence.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
import uuid
from datetime import datetime
from pathlib import Path

DEFAULT_PROJECT = 'default'
ROLES = {'viewer', 'staff', 'manager'}
CASE_TO_ALARM = {'waiting': 'pending', 'accepted': 'handling', 'arrived': 'handling',
                 'resolved': 'resolved', 'closed': 'closed'}


class AccessError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status
        super().__init__(code)


def token_hash(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


def password_hash(password, *, salt=None):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise AccessError('password_length_12_to_128')
    salt = salt or secrets.token_hex(16)
    value = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 600_000).hex()
    return f'pbkdf2_sha256$600000${salt}${value}'


def check_password(password, stored):
    try:
        name, rounds, salt, expected = stored.split('$')
        if name != 'pbkdf2_sha256' or not 1 <= int(rounds) <= 1_000_000:
            return False
        actual = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), int(rounds)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, AttributeError):
        return False


def public_user(row):
    return {key: row[key] for key in ('id', 'username', 'display_name', 'is_admin', 'is_active')}


class ProjectAccessStore:
    def __init__(self, db):
        self.db = db

    def init_schema(self):
        with self.db._get_connection() as conn:
            existing = conn.execute("SELECT 1 FROM sqlite_master WHERE name='access_projects'").fetchone()
            has_data = conn.execute('SELECT 1 FROM elevators LIMIT 1').fetchone()
        if not existing and has_data:
            folder = Path(self.db.db_path).resolve().parent/'backups'
            folder.mkdir(parents=True,exist_ok=True)
            backup = folder/('before-project-access-'+uuid.uuid4().hex+'.sqlite3')
            with sqlite3.connect(self.db.db_path) as source, sqlite3.connect(backup) as target:
                source.backup(target)
        with self.db._get_connection(write=True) as conn:
            statements = [
                '''CREATE TABLE IF NOT EXISTS access_projects (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1)''',
                '''CREATE TABLE IF NOT EXISTS access_settings (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL)''',
                '''CREATE TABLE IF NOT EXISTS access_users (
                    id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL, is_admin INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1)''',
                '''CREATE TABLE IF NOT EXISTS access_memberships (
                    user_id TEXT NOT NULL, project_id TEXT NOT NULL, role TEXT NOT NULL,
                    on_duty INTEGER NOT NULL DEFAULT 0, notify_enabled INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY(user_id, project_id),
                    FOREIGN KEY(user_id) REFERENCES access_users(id),
                    FOREIGN KEY(project_id) REFERENCES access_projects(id))''',
                '''CREATE TABLE IF NOT EXISTS access_sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, csrf_hash TEXT NOT NULL,
                    expires_at REAL NOT NULL, owner_fingerprint TEXT NOT NULL DEFAULT '')''',
                '''CREATE TABLE IF NOT EXISTS access_login_limits (
                    key TEXT PRIMARY KEY, failures INTEGER NOT NULL, blocked_until REAL NOT NULL)''',
                '''CREATE TABLE IF NOT EXISTS access_elevator_projects (
                    elevator_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES access_projects(id))''',
                '''CREATE TABLE IF NOT EXISTS access_alarm_projects (
                    alarm_id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES access_projects(id))''',
                '''CREATE TABLE IF NOT EXISTS access_cases (
                    alarm_id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'waiting',
                    claimant_id TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0,
                    timeline_json TEXT NOT NULL DEFAULT '[]')''',
                '''CREATE TABLE IF NOT EXISTS access_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, actor_id TEXT NOT NULL,
                    project_id TEXT NOT NULL, action TEXT NOT NULL, resource_id TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '{}')''',
                '''CREATE TABLE IF NOT EXISTS access_notification_routes (
                    project_id TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0,
                    corp_id TEXT NOT NULL, agent_id TEXT NOT NULL, secret_env TEXT NOT NULL,
                    public_base_url TEXT NOT NULL,
                    FOREIGN KEY(project_id) REFERENCES access_projects(id))''',
                '''CREATE TABLE IF NOT EXISTS access_notification_bindings (
                    user_id TEXT NOT NULL, project_id TEXT NOT NULL, corp_id TEXT NOT NULL,
                    provider_user_id TEXT NOT NULL,
                    PRIMARY KEY(user_id, project_id),
                    UNIQUE(project_id, corp_id, provider_user_id))''',
                '''CREATE TABLE IF NOT EXISTS access_notifications (
                    id TEXT PRIMARY KEY, alarm_id TEXT NOT NULL, project_id TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'initial',
                    status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
                    available_at REAL NOT NULL, lease_until REAL NOT NULL DEFAULT 0,
                    message_id TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
                    UNIQUE(alarm_id, user_id, kind))''',
                '''CREATE TABLE IF NOT EXISTS access_notification_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, notification_id TEXT NOT NULL,
                    attempt INTEGER NOT NULL, started_at REAL NOT NULL, finished_at REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', duration_ms REAL NOT NULL DEFAULT 0)''',
                '''CREATE TABLE IF NOT EXISTS access_simulations (
                    alarm_id TEXT PRIMARY KEY, actor_id TEXT NOT NULL, created_at REAL NOT NULL)''',
                '''CREATE TABLE IF NOT EXISTS access_notification_policies (
                    project_id TEXT PRIMARY KEY,ack_mode TEXT NOT NULL,rules_json TEXT NOT NULL)''',
                '''CREATE TABLE IF NOT EXISTS access_alarm_response_rules (
                    alarm_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,priority TEXT NOT NULL,ack_mode TEXT NOT NULL,
                    ack_timeout_seconds INTEGER NOT NULL,repeat_interval_seconds INTEGER NOT NULL,max_repeats INTEGER NOT NULL)''',
                '''CREATE TABLE IF NOT EXISTS access_alarm_receipts (
                    alarm_id TEXT NOT NULL,user_id TEXT NOT NULL,actor_name TEXT NOT NULL,
                    confirmed_at REAL NOT NULL,source TEXT NOT NULL,PRIMARY KEY(alarm_id,user_id))''',
                '''CREATE TABLE IF NOT EXISTS access_alarm_receipt_targets (
                    alarm_id TEXT NOT NULL,user_id TEXT NOT NULL,PRIMARY KEY(alarm_id,user_id))''',
                'CREATE INDEX IF NOT EXISTS access_sessions_expiry ON access_sessions(expires_at)',
                'CREATE INDEX IF NOT EXISTS access_alarm_project ON access_alarm_projects(project_id)',
                'CREATE INDEX IF NOT EXISTS access_notification_queue ON access_notifications(status, available_at)',
                'CREATE INDEX IF NOT EXISTS access_attempt_notification ON access_notification_attempts(notification_id,id)',
            ]
            for statement in statements:
                conn.execute(statement)
            # Additive migration from the first H5 development schema.
            for table, columns in {
                'access_projects': {'is_test':'INTEGER NOT NULL DEFAULT 0'},
                'access_notifications': {name:'REAL NOT NULL DEFAULT 0' for name in
                    ('created_at','first_started_at','started_at','finished_at','accepted_at','duration_ms')},
            }.items():
                existing_columns={row['name'] for row in conn.execute('PRAGMA table_info('+table+')')}
                for name, declaration in columns.items():
                    if name not in existing_columns:conn.execute(f'ALTER TABLE {table} ADD COLUMN {name} {declaration}')
            conn.execute('INSERT OR IGNORE INTO access_projects(id,name) VALUES (?,?)',
                         (DEFAULT_PROJECT, '默认项目（待分配）'))
            conn.execute('''INSERT OR IGNORE INTO access_elevator_projects(elevator_id,project_id)
                            SELECT id,? FROM elevators''', (DEFAULT_PROJECT,))
            # Backfill historical ownership, but never enqueue old alarms on upgrade.
            conn.execute('''INSERT OR IGNORE INTO access_alarm_projects(alarm_id,project_id)
                SELECT a.id,COALESCE(e.project_id,?) FROM alarms a
                LEFT JOIN access_elevator_projects e ON e.elevator_id=a.elevator_id''', (DEFAULT_PROJECT,))
            self._isolation = conn.execute("SELECT 1 FROM access_settings WHERE key='isolation_enabled' AND value='1'").fetchone() is not None

    def isolation_enabled(self):
        if not self._isolation:
            with self.db._get_connection() as conn:
                self._isolation = conn.execute("SELECT 1 FROM access_settings WHERE key='isolation_enabled' AND value='1'").fetchone() is not None
        return self._isolation

    @staticmethod
    def audit(conn, actor, project, action, resource, detail=None):
        conn.execute('INSERT INTO access_audit(at,actor_id,project_id,action,resource_id,detail) VALUES (?,?,?,?,?,?)',
                     (datetime.now().isoformat(), actor, project, action, resource, json.dumps(detail or {}, ensure_ascii=False)))

    def create_project(self, name, actor, is_test=False):
        name = name.strip()
        if not 1 <= len(name) <= 100:
            raise AccessError('project_name_required')
        identifier = uuid.uuid4().hex
        with self.db._get_connection(write=True) as conn:
            conn.execute('INSERT INTO access_projects(id,name,is_test) VALUES (?,?,?)', (identifier, name, int(is_test)))
            self.audit(conn, actor, identifier, 'project.create', identifier)
        return dict(id=identifier, name=name, is_active=True, is_test=bool(is_test))

    def create_user(self, username, display_name, password, is_admin, actor):
        import re
        username = username.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9_.-]{2,63}', username):
            raise AccessError('username_3_to_64_ascii')
        if not display_name.strip() or len(display_name)>80:
            raise AccessError('display_name_required')
        hashed = password_hash(password)
        identifier = uuid.uuid4().hex
        try:
            with self.db._get_connection(write=True) as conn:
                conn.execute('INSERT INTO access_users(id,username,display_name,password_hash,is_admin) VALUES (?,?,?,?,?)',
                             (identifier, username, display_name.strip(), hashed, int(is_admin)))
                conn.execute("INSERT OR REPLACE INTO access_settings(key,value) VALUES ('isolation_enabled','1')")
                self.audit(conn, actor, '', 'user.create', identifier)
            self._isolation = True
        except sqlite3.IntegrityError:
            raise AccessError('username_exists', 409)
        return dict(id=identifier, username=username, display_name=display_name.strip(), is_admin=bool(is_admin), is_active=True)

    def change_user(self, identifier, *, active, password, actor):
        hashed = password_hash(password) if password else None
        with self.db._get_connection(write=True) as conn:
            if not conn.execute('SELECT 1 FROM access_users WHERE id=?', (identifier,)).fetchone():
                raise AccessError('user_not_found', 404)
            conn.execute('UPDATE access_users SET is_active=? WHERE id=?', (int(active), identifier))
            if hashed:
                conn.execute('UPDATE access_users SET password_hash=? WHERE id=?', (hashed, identifier))
            conn.execute('DELETE FROM access_sessions WHERE user_id=?', (identifier,))
            self.audit(conn, actor, '', 'user.update_and_revoke_sessions', identifier)

    def set_membership(self, user, project, role, on_duty, notify, actor):
        if role not in ROLES:
            raise AccessError('invalid_project_role')
        with self.db._get_connection(write=True) as conn:
            if not conn.execute('SELECT 1 FROM access_users WHERE id=?', (user,)).fetchone():
                raise AccessError('user_not_found', 404)
            if not conn.execute('SELECT 1 FROM access_projects WHERE id=? AND is_active=1', (project,)).fetchone():
                raise AccessError('project_not_found', 404)
            conn.execute('INSERT OR REPLACE INTO access_memberships VALUES (?,?,?,?,?)',
                         (user, project, role, int(on_duty), int(notify)))
            self.audit(conn, actor, project, 'membership.set', user, dict(role=role, on_duty=on_duty, notify=notify))

    def remove_membership(self, user, project, actor):
        with self.db._get_connection(write=True) as conn:
            conn.execute('DELETE FROM access_memberships WHERE user_id=? AND project_id=?', (user, project))
            self.audit(conn, actor, project, 'membership.remove', user)

    def assign_elevator(self, elevator, project, actor):
        with self.db._get_connection(write=True) as conn:
            if not conn.execute('SELECT 1 FROM elevators WHERE id=?', (elevator,)).fetchone():
                raise AccessError('elevator_not_found', 404)
            if not conn.execute('SELECT 1 FROM access_projects WHERE id=? AND is_active=1', (project,)).fetchone():
                raise AccessError('project_not_found', 404)
            conn.execute('INSERT OR REPLACE INTO access_elevator_projects VALUES (?,?)', (elevator, project))
            self.audit(conn, actor, project, 'elevator.assign_project', elevator)

    def login(self, username, password, remote):
        username = username.strip().lower()
        now = time.time()
        keys = [token_hash('account:'+username), token_hash('remote:'+remote)]
        with self.db._get_connection() as conn:
            for key in keys:
                limit = conn.execute('SELECT * FROM access_login_limits WHERE key=?', (key,)).fetchone()
                if limit and limit['blocked_until']>now:
                    raise AccessError('login_rate_limited', 429)
            row = conn.execute('SELECT * FROM access_users WHERE username=?', (username,)).fetchone()
        valid = check_password(password, row['password_hash'] if row else
            'pbkdf2_sha256$600000$dummy$'+'0'*64)
        if not row or not row['is_active'] or not valid:
            with self.db._get_connection(write=True) as conn:
                for key in keys:
                    previous = conn.execute('SELECT * FROM access_login_limits WHERE key=?', (key,)).fetchone()
                    failures = (previous['failures'] if previous and previous['blocked_until']>now-900 else 0)+1
                    conn.execute('INSERT OR REPLACE INTO access_login_limits VALUES (?,?,?)',
                                 (key, failures, now+900 if failures>=8 else now))
            raise AccessError('invalid_staff_credentials', 401)
        with self.db._get_connection(write=True) as conn:
            conn.execute('DELETE FROM access_login_limits WHERE key=?', (keys[0],))
        return self.new_session(row['id']), public_user(row)

    def new_session(self, user_id, owner_fingerprint=''):
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.db._get_connection(write=True) as conn:
            conn.execute('DELETE FROM access_sessions WHERE expires_at<?', (time.time(),))
            conn.execute('INSERT INTO access_sessions VALUES (?,?,?,?,?)',
                         (token_hash(token), user_id, token_hash(csrf), time.time()+8*3600, owner_fingerprint))
        return token, csrf

    def identity(self, token, owner_token=''):
        if not token:
            return None
        with self.db._get_connection() as conn:
            session = conn.execute('SELECT * FROM access_sessions WHERE token_hash=? AND expires_at>?',
                                   (token_hash(token), time.time())).fetchone()
            if not session:
                return None
            if session['user_id']=='__owner__':
                if not owner_token or not hmac.compare_digest(session['owner_fingerprint'], token_hash(owner_token)):
                    return None
                return dict(id='__owner__', username='owner', display_name='系统管理员', is_admin=True,
                            is_active=True, csrf_hash=session['csrf_hash'])
            row = conn.execute('SELECT * FROM access_users WHERE id=? AND is_active=1', (session['user_id'],)).fetchone()
            return {**public_user(row), 'csrf_hash':session['csrf_hash']} if row else None

    def logout(self, token):
        with self.db._get_connection(write=True) as conn:
            conn.execute('DELETE FROM access_sessions WHERE token_hash=?', (token_hash(token),))

    def projects_for(self, user):
        with self.db._get_connection() as conn:
            if user['is_admin']:
                return [dict(r, role='manager', on_duty=False) for r in conn.execute('SELECT * FROM access_projects WHERE is_active=1')]
            return [dict(r) for r in conn.execute('''SELECT p.*,m.role,m.on_duty,m.notify_enabled
                FROM access_projects p JOIN access_memberships m ON m.project_id=p.id
                WHERE m.user_id=? AND p.is_active=1''', (user['id'],))]

    @staticmethod
    def require_project(conn, user, project, *, write=False, manager=False):
        if user['is_admin']:
            if conn.execute('SELECT 1 FROM access_projects WHERE id=? AND is_active=1', (project,)).fetchone():
                return 'manager'
            raise AccessError('resource_not_found', 404)
        row = conn.execute('''SELECT m.role FROM access_memberships m JOIN access_projects p ON p.id=m.project_id
            WHERE m.user_id=? AND m.project_id=? AND p.is_active=1''', (user['id'], project)).fetchone()
        if not row:
            raise AccessError('resource_not_found', 404)
        if (write and row['role']=='viewer') or (manager and row['role']!='manager'):
            raise AccessError('project_action_forbidden', 403)
        return row['role']

    def elevator_project(self, conn, identifier):
        row = conn.execute('SELECT project_id FROM access_elevator_projects WHERE elevator_id=?', (identifier,)).fetchone()
        return row['project_id'] if row else DEFAULT_PROJECT

    def register_alarm(self, conn, alarm):
        project = self.elevator_project(conn, alarm.elevator_id)
        inserted = conn.execute('INSERT OR IGNORE INTO access_alarm_projects VALUES (?,?)', (alarm.id, project)).rowcount
        simulation=(alarm.extra_data or {}).get('project_access_simulation')
        if not isinstance(simulation,dict):simulation=None
        if simulation:
            conn.execute('INSERT OR IGNORE INTO access_simulations VALUES (?,?,?)',
                (alarm.id,str(simulation.get('actor_id','')),time.time()))
        if inserted and alarm.status.value=='pending' and not simulation:
            self.enqueue_recipients(conn, alarm.id, project)
        if inserted and alarm.status.value=='pending':
            from .alarm_receipts import snapshot_rule
            snapshot_rule(conn,alarm.id,project,alarm.alarm_type.value,alarm.level.value)
        # A delayed voice/media callback must not revert a mobile disposition.
        case = conn.execute('SELECT * FROM access_cases WHERE alarm_id=?', (alarm.id,)).fetchone()
        if case and case['state']!='waiting':
            from ..models.alarm import AlarmStatus
            alarm.status = AlarmStatus(CASE_TO_ALARM[case['state']])
            events=json.loads(case['timeline_json'])
            last=events[-1]
            alarm.handler, alarm.handle_note=last.get('handler_name') or last['actor_name'],last['note']
            resolved=next((e['at'] for e in events if e['action']=='resolve'),None)
            if resolved:alarm.resolved_at=datetime.fromisoformat(resolved)
            alarm.updated_at=datetime.fromisoformat(last['at'])
            conn.execute('UPDATE alarms SET status=?,handler=?,handle_note=?,resolved_at=?,updated_at=? WHERE id=?',
                (alarm.status.value,alarm.handler,alarm.handle_note,resolved,last['at'],alarm.id))

    def reconcile_work_order(self, conn, order):
        """Late post-processing must preserve the mobile case disposition."""
        case=conn.execute('SELECT * FROM access_cases WHERE alarm_id=?',(order.alarm_id,)).fetchone()
        if not case or case['state']=='waiting':return
        from ..models.work_order import WorkOrderStatus
        events=json.loads(case['timeline_json'])
        previous=conn.execute('SELECT timeline_json FROM work_orders WHERE id=?',(order.id,)).fetchone()
        timeline=json.loads(previous['timeline_json'] or '[]') if previous else list(order.timeline or [])
        for entry in order.timeline or []:
            if entry not in timeline:timeline.append(entry)
        for event in events:
            entry=dict(type='mobile_'+event['action'],at=event['at'],operator_id=event['actor_id'],
                operator_name=event['actor_name'],note=event['note'])
            if event['action']=='transfer':entry.update(target_id=event['target_id'],target_name=event['target_name'])
            if entry not in timeline:timeline.append(entry)
        order.timeline=timeline
        order.status=WorkOrderStatus(CASE_TO_ALARM[case['state']])
        order.notes=events[-1]['note']
        order.updated_at=datetime.fromisoformat(events[-1]['at'])
        resolved=next((e['at'] for e in events if e['action']=='resolve'),None)
        if resolved:order.resolved_at=datetime.fromisoformat(resolved)

    def enqueue_recipients(self, conn, alarm_id, project, *, kind='initial'):
        recipients = conn.execute('''SELECT u.id FROM access_memberships m JOIN access_users u ON u.id=m.user_id
            WHERE m.project_id=? AND m.on_duty=1 AND m.notify_enabled=1 AND m.role!='viewer' AND u.is_active=1''', (project,)).fetchall()
        for recipient in recipients:
            now=time.time()
            conn.execute('''INSERT OR IGNORE INTO access_notifications(id,alarm_id,project_id,user_id,kind,available_at,created_at)
                VALUES (?,?,?,?,?,?,?)''', (uuid.uuid4().hex, alarm_id, project, recipient['id'], kind, now, now))
        if not recipients:
            conn.execute('''INSERT OR IGNORE INTO access_notifications
                (id,alarm_id,project_id,user_id,kind,status,available_at,created_at,reason) VALUES (?,?,?,'',?,'blocked',?,?,'no_on_duty_recipient')''',
                (uuid.uuid4().hex, alarm_id, project, kind, time.time(),time.time()))

    def create_simulation(self, project, alarm_type, actor):
        """Persist a marked office case without entering camera, voice or push callbacks."""
        from ..models.alarm import Alarm,AlarmType
        from ..models.elevator import Elevator
        if alarm_type not in {'trap','door_block','door_cycle'}:raise AccessError('invalid_simulation_type')
        with self.db._get_connection() as conn:
            row=conn.execute('SELECT * FROM access_projects WHERE id=? AND is_active=1',(project,)).fetchone()
            if not row or not row['is_test']:raise AccessError('office_test_project_required',409)
        elevator_id='office-simulation-'+project
        elevator=self.db.get_elevator(elevator_id)
        if elevator and (elevator.is_active or elevator.rtsp_url):raise AccessError('simulation_device_conflict',409)
        if not elevator:
            self.db.save_elevator(Elevator(id=elevator_id,name='办公室模拟电梯',location=row['name'],is_active=False))
        self.assign_elevator(elevator_id,project,actor)
        alarm=Alarm(id=uuid.uuid4().hex,elevator_id=elevator_id,elevator_name='【办公室模拟】'+row['name'],
            alarm_type=AlarmType(alarm_type),location=row['name'],
            description='办公室模拟报警，仅验证页面处置流程；未调用摄像机、语音或真实消息发送。',
            extra_data={'project_access_simulation':{'actor_id':actor}})
        self.db.save_alarm(alarm)
        with self.db._get_connection(write=True) as conn:self.audit(conn,actor,project,'simulation.create',alarm.id)
        return dict(alarm_id=alarm.id,simulated=True,notifications_sent=False)

    def case_action(self, user, alarm_id, action, note, expected_version):
        allowed = {'accept':('waiting','accepted'), 'arrive':('accepted','arrived'),
                   'resolve':('arrived','resolved'), 'close':('resolved','closed')}
        if action not in allowed or len(note)>2000:
            raise AccessError('invalid_case_action')
        if action in {'resolve','close'} and not note.strip():
            raise AccessError('resolution_note_required')
        with self.db._get_connection(write=True) as conn:
            # Reserve the write transaction before reading claimant/version.
            conn.execute('BEGIN IMMEDIATE')
            ownership = conn.execute('SELECT project_id FROM access_alarm_projects WHERE alarm_id=?', (alarm_id,)).fetchone()
            if not ownership:
                raise AccessError('resource_not_found', 404)
            role = self.require_project(conn, user, ownership['project_id'], write=True)
            alarm = conn.execute('SELECT * FROM alarms WHERE id=?', (alarm_id,)).fetchone()
            if not alarm:
                raise AccessError('resource_not_found', 404)
            row = conn.execute('SELECT * FROM access_cases WHERE alarm_id=?', (alarm_id,)).fetchone()
            if not row:
                # Do not reopen alarms already handled through the desktop.
                completed_order=conn.execute("SELECT 1 FROM work_orders WHERE alarm_id=? AND status IN ('resolved','closed') LIMIT 1",(alarm_id,)).fetchone()
                if alarm['status']!='pending' or completed_order:
                    raise AccessError('legacy_alarm_already_handled', 409)
                conn.execute('INSERT INTO access_cases(alarm_id) VALUES (?)', (alarm_id,))
                row = conn.execute('SELECT * FROM access_cases WHERE alarm_id=?', (alarm_id,)).fetchone()
            if row['version']!=expected_version:
                raise AccessError('case_changed_refresh', 409)
            before, after = allowed[action]
            if row['state']!=before:
                raise AccessError('invalid_case_transition', 409)
            if action in {'arrive','resolve'} and row['claimant_id']!=user['id'] and role!='manager':
                raise AccessError('case_claimed_by_other', 403)
            if action=='close' and role!='manager':
                raise AccessError('manager_review_required', 403)
            claimant = user['id'] if action=='accept' else row['claimant_id']
            stamp = datetime.now().isoformat()
            timeline=json.loads(row['timeline_json'])
            timeline.append(dict(action=action,at=stamp,actor_id=user['id'],actor_name=user['display_name'],note=note.strip()))
            conn.execute('''UPDATE access_cases SET state=?,claimant_id=?,version=version+1,timeline_json=?
                WHERE alarm_id=? AND version=?''', (after,claimant,json.dumps(timeline,ensure_ascii=False),alarm_id,expected_version))
            conn.execute('UPDATE alarms SET status=?,handler=?,handle_note=?,updated_at=? WHERE id=?',
                         (CASE_TO_ALARM[after],user['display_name'],note.strip(),stamp,alarm_id))
            if action=='resolve':
                conn.execute('UPDATE alarms SET resolved_at=? WHERE id=?', (stamp,alarm_id))
            # Update the existing work order(s), never create a second mobile ticket.
            for order in conn.execute('SELECT * FROM work_orders WHERE alarm_id=?', (alarm_id,)).fetchall():
                events=json.loads(order['timeline_json'] or '[]')
                events.append(dict(type='mobile_'+action,at=stamp,operator_id=user['id'],operator_name=user['display_name'],note=note.strip()))
                conn.execute('UPDATE work_orders SET status=?,notes=?,updated_at=?,timeline_json=?,resolved_at=? WHERE id=?',
                    (CASE_TO_ALARM[after],note.strip(),stamp,json.dumps(events,ensure_ascii=False),
                     stamp if action=='resolve' else order['resolved_at'],order['id']))
            self.audit(conn,user['id'],ownership['project_id'],'case.'+action,alarm_id,dict(version=expected_version+1))
            if action=='accept':
                from .alarm_receipts import confirm_receipt_conn
                confirm_receipt_conn(self,conn,user,alarm_id,source='accept')
        return dict(state=after,claimant_id=claimant,version=expected_version+1,timeline=timeline)

    def admin_snapshot(self):
        with self.db._get_connection() as conn:
            return dict(projects=[dict(r) for r in conn.execute('SELECT * FROM access_projects')],
                users=[public_user(r) for r in conn.execute('SELECT * FROM access_users')],
                memberships=[dict(r) for r in conn.execute('SELECT * FROM access_memberships')],
                elevators=[dict(r) for r in conn.execute('''SELECT e.id,e.name,p.project_id FROM elevators e
                    LEFT JOIN access_elevator_projects p ON p.elevator_id=e.id''')],
                routes=[dict(r) for r in conn.execute('SELECT * FROM access_notification_routes')],
                bindings=[dict(r) for r in conn.execute('SELECT * FROM access_notification_bindings')],
                notifications=[dict(r) for r in conn.execute('SELECT * FROM access_notifications ORDER BY available_at DESC LIMIT 100')],
                isolation_enabled=self.isolation_enabled())
