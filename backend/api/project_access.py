"""Employee H5 API. All reads and mutations are scoped on the server."""
from __future__ import annotations

import hmac
import json
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter,Depends,HTTPException,Request,Response
from fastapi.responses import FileResponse
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel,Field
from typing import Literal

from ..services.project_access import AccessError,token_hash,CASE_TO_ALARM
from ..services.project_access_guard import access_store,header_is_owner,owner_token,SESSION_COOKIE
from ..runtime_context import get_runtime_optional
from ..services.mobile_alarm_evidence import mobile_evidence,evidence_path,IMAGE_TYPES,json_value
from ..services.alarm_receipts import project_policy,receipt_summary,confirm_receipt_conn,alarm_priority,PRIORITY_LABELS,DEFAULT_RULES

router=APIRouter(prefix='/api/access',tags=['项目与员工手机端'])
CSRF_COOKIE='elevator_staff_csrf'


def store_for(request):
    store=access_store(request)
    if not store:raise HTTPException(503,'project_access_not_initialized')
    return store


def translate(call,*args,**kwargs):
    try:return call(*args,**kwargs)
    except AccessError as error:raise HTTPException(error.status,error.code) from error


def same_origin(request):
    origin=request.headers.get('origin')
    if origin:
        parsed=urlparse(origin)
        if parsed.netloc!=request.headers.get('host') or parsed.scheme!=request.url.scheme:
            raise HTTPException(403,'cross_origin_write_forbidden')


def require_staff(request:Request):
    store=store_for(request)
    user=store.identity(request.cookies.get(SESSION_COOKIE,''),owner_token(request))
    if not user:raise HTTPException(401,'staff_login_required')
    if request.method not in {'GET','HEAD','OPTIONS'}:
        same_origin(request)
        csrf=request.headers.get('x-staff-csrf','')
        if not csrf or not hmac.compare_digest(token_hash(csrf),user['csrf_hash']):
            raise HTTPException(403,'staff_csrf_required')
    return user


def require_admin(request:Request):
    if header_is_owner(request,request.headers):
        same_origin(request)
        return dict(id='__owner__',is_admin=True,display_name='系统管理员')
    user=require_staff(request)
    if not user['is_admin']:raise HTTPException(403,'platform_admin_required')
    return user


def require_case_operator(request:Request):
    if header_is_owner(request,request.headers):
        same_origin(request)
        return dict(id='__owner__',is_admin=True,display_name='系统管理员')
    return require_staff(request)


class LoginBody(BaseModel):
    username:str=Field(min_length=1,max_length=64)
    password:str=Field(min_length=1,max_length=128)


@router.post('/login')
def login(body:LoginBody,request:Request,response:Response):
    same_origin(request)
    store=store_for(request)
    pair,user=translate(store.login,body.username,body.password,request.client.host if request.client else 'unknown')
    token,csrf=pair
    response.set_cookie(SESSION_COOKIE,token,httponly=True,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')
    response.set_cookie(CSRF_COOKIE,csrf,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')
    response.headers['Cache-Control']='no-store'
    return dict(user=user,csrf_token=csrf,projects=store.projects_for(user))


@router.get('/me')
def me(request:Request,response:Response,user=Depends(require_staff)):
    # Reuse the browser's nonce so another tab does not invalidate a form.
    import secrets
    csrf=request.cookies.get(CSRF_COOKIE,'')
    if not csrf or not hmac.compare_digest(token_hash(csrf),user['csrf_hash']):
        csrf=secrets.token_urlsafe(32)
        with store_for(request).db._get_connection(write=True) as conn:
            conn.execute('UPDATE access_sessions SET csrf_hash=? WHERE token_hash=?',
                (token_hash(csrf),token_hash(request.cookies[SESSION_COOKIE])))
        response.set_cookie(CSRF_COOKIE,csrf,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')
    response.headers['Cache-Control']='no-store'
    return dict(user={k:v for k,v in user.items() if k!='csrf_hash'},csrf_token=csrf,projects=store_for(request).projects_for(user))


@router.post('/logout')
def logout(request:Request,response:Response,user=Depends(require_staff)):
    store_for(request).logout(request.cookies.get(SESSION_COOKIE,''))
    response.delete_cookie(SESSION_COOKIE,path='/')
    response.delete_cookie(CSRF_COOKIE,path='/')
    return dict(logged_out=True)


@router.get('/admin')
def admin_snapshot(request:Request,user=Depends(require_admin)):
    return store_for(request).admin_snapshot()


class ProjectBody(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    is_test:bool=False


@router.post('/admin/projects')
def create_project(body:ProjectBody,request:Request,user=Depends(require_admin)):
    return translate(store_for(request).create_project,body.name,user['id'],is_test=body.is_test)


class SimulationBody(BaseModel):
    alarm_type:str=Field(pattern=r'^(trap|door_block|door_cycle)$')


@router.post('/admin/projects/{project}/simulations')
def create_simulation(project:str,body:SimulationBody,request:Request,user=Depends(require_admin)):
    return translate(store_for(request).create_simulation,project,body.alarm_type,user['id'])


@router.get('/admin/projects/{project}/notification-status')
def notification_status(project:str,request:Request,user=Depends(require_admin)):
    from ..services.project_notification_diagnostics import project_notification_status
    store=project_scope(request,user,project)
    runtime=get_runtime_optional(request)
    return project_notification_status(store,project,getattr(runtime,'project_notifications',None))


@router.get('/projects/{project}/follow-ups')
def followups(project:str,request:Request,priority:str='',status:str='pending',before:str='',limit:int=30,user=Depends(require_case_operator)):
    from ..services.project_case_operations import project_followups
    return translate(project_followups,store_for(request),user,project,priority=priority,status=status,before=before,limit=limit)


class ReminderRule(BaseModel):
    ack_timeout_seconds:int=Field(ge=10,le=3600)
    repeat_interval_seconds:int=Field(ge=10,le=86400)
    max_repeats:int=Field(ge=0,le=10)


class NotificationPolicyBody(BaseModel):
    ack_mode:Literal['any','all']='any'
    rules:dict[str,ReminderRule]


@router.get('/admin/projects/{project}/notification-policy')
def get_notification_policy(project:str,request:Request,user=Depends(require_admin)):
    store=project_scope(request,user,project)
    with store.db._get_connection() as conn:return project_policy(conn,project)


@router.put('/admin/projects/{project}/notification-policy')
def set_notification_policy(project:str,body:NotificationPolicyBody,request:Request,user=Depends(require_admin)):
    store=project_scope(request,user,project)
    if set(body.rules)!=set(DEFAULT_RULES):raise HTTPException(422,'all_priority_rules_required')
    rules={key:value.model_dump() for key,value in body.rules.items()}
    with store.db._get_connection(write=True) as conn:
        conn.execute('''INSERT INTO access_notification_policies VALUES (?,?,?)
            ON CONFLICT(project_id) DO UPDATE SET ack_mode=excluded.ack_mode,rules_json=excluded.rules_json''',
            (project,body.ack_mode,json.dumps(rules)))
        store.audit(conn,user['id'],project,'notification.policy.update',project,dict(ack_mode=body.ack_mode,rules=rules))
    return dict(saved=True,applies_to_new_alarms=True)


@router.get('/admin/projects/{project}/notifications')
def project_notifications(project:str,request:Request,before:str='',limit:int=50,user=Depends(require_admin)):
    from ..services.project_notification_diagnostics import notification_metrics
    store=project_scope(request,user,project)
    clauses=['n.project_id=?'];args=[project]
    stamp_sql='COALESCE(NULLIF(n.created_at,0),n.available_at)'
    if before:
        try:stamp,identifier=before.rsplit('|',1);stamp=float(stamp)
        except ValueError:raise HTTPException(422,'invalid_notification_cursor')
        clauses.append(f'({stamp_sql}<? OR ({stamp_sql}=? AND n.id<?))');args.extend([stamp,stamp,identifier])
    limit=max(1,min(limit,100))
    with store.db._get_connection() as conn:
        rows=conn.execute(f'''SELECT n.*,{stamp_sql} AS sort_at FROM access_notifications n WHERE '''+
            ' AND '.join(clauses)+f' ORDER BY {stamp_sql} DESC,n.id DESC LIMIT ?',(*args,limit)).fetchall()
    return dict(items=[notification_metrics(r) for r in rows],next_cursor=
        str(rows[-1]['sort_at'])+'|'+rows[-1]['id'] if len(rows)==limit else '')


@router.get('/admin/notifications/{identifier}')
def notification_detail(identifier:str,request:Request,user=Depends(require_admin)):
    from ..services.project_notification_diagnostics import notification_metrics
    with store_for(request).db._get_connection() as conn:
        row=conn.execute('SELECT * FROM access_notifications WHERE id=?',(identifier,)).fetchone()
        if not row:raise HTTPException(404,'notification_not_found')
        attempts=[dict(r) for r in conn.execute('SELECT * FROM access_notification_attempts WHERE notification_id=? ORDER BY id',(identifier,))]
        alarm=conn.execute('SELECT a.*,? AS project_id FROM alarms a WHERE id=?',(row['project_id'],row['alarm_id'])).fetchone()
        receipts=receipt_summary(conn,alarm,user) if alarm else None
    return dict(notification=notification_metrics(row),attempts=attempts,receipt=receipts)


class UserBody(BaseModel):
    username:str=Field(min_length=3,max_length=64)
    display_name:str=Field(min_length=1,max_length=80)
    password:str=Field(min_length=12,max_length=128)
    is_admin:bool=False


@router.post('/admin/users')
def create_user(body:UserBody,request:Request,response:Response,user=Depends(require_admin)):
    runtime=get_runtime_optional(request)
    if not owner_token(request) or not getattr(runtime.system_config,'auth_enabled',False):
        raise HTTPException(409,'configure_owner_token_before_enrollment')
    store=store_for(request)
    created=translate(store.create_user,body.username,body.display_name,body.password,body.is_admin,user['id'])
    # Upgraded desktop clients may still have only the old header token.
    # Establish an owner cookie so their next websocket reconnect is authorized.
    if header_is_owner(request,request.headers) and not store.identity(request.cookies.get(SESSION_COOKIE,''),owner_token(request)):
        token,csrf=store.new_session('__owner__',token_hash(owner_token(request)))
        response.set_cookie(SESSION_COOKIE,token,httponly=True,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')
        response.set_cookie(CSRF_COOKIE,csrf,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')
    return created


class UserChange(BaseModel):
    is_active:bool=True
    password:str=Field(default='',max_length=128)


@router.put('/admin/users/{identifier}')
def change_user(identifier:str,body:UserChange,request:Request,user=Depends(require_admin)):
    if identifier==user['id'] and not body.is_active:raise HTTPException(409,'cannot_disable_self')
    translate(store_for(request).change_user,identifier,active=body.is_active,password=body.password,actor=user['id'])
    return dict(updated=True)


class MembershipBody(BaseModel):
    user_id:str
    project_id:str
    role:str='staff'
    on_duty:bool=False
    notify_enabled:bool=True


@router.put('/admin/memberships')
def membership(body:MembershipBody,request:Request,user=Depends(require_admin)):
    translate(store_for(request).set_membership,body.user_id,body.project_id,body.role,body.on_duty,body.notify_enabled,user['id'])
    return dict(updated=True)


@router.delete('/admin/memberships/{project}/{employee}')
def delete_membership(project:str,employee:str,request:Request,user=Depends(require_admin)):
    store_for(request).remove_membership(employee,project,user['id'])
    return dict(updated=True)


class ElevatorProjectBody(BaseModel):
    project_id:str


@router.put('/admin/elevators/{identifier}/project')
def assign_elevator(identifier:str,body:ElevatorProjectBody,request:Request,user=Depends(require_admin)):
    translate(store_for(request).assign_elevator,identifier,body.project_id,user['id'])
    return dict(updated=True,historical_alarm_ownership_unchanged=True)


class RouteBody(BaseModel):
    enabled:bool=False
    corp_id:str=Field(min_length=1,max_length=100)
    agent_id:str=Field(pattern=r'^\d{1,12}$')
    secret_env:str=Field(pattern=r'^[A-Z][A-Z0-9_]{2,100}$')
    public_base_url:str=Field(max_length=300)


@router.put('/admin/projects/{project}/notification-route')
def notification_route(project:str,body:RouteBody,request:Request,user=Depends(require_admin)):
    import ipaddress
    parsed=urlparse(body.public_base_url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {'','/'}:
        raise HTTPException(422,'public_https_base_url_required')
    if parsed.hostname in {'localhost','127.0.0.1','::1'}:raise HTTPException(422,'mobile_url_not_reachable')
    try:
        if not ipaddress.ip_address(parsed.hostname).is_global:raise HTTPException(422,'public_hostname_required')
    except ValueError:pass
    store=store_for(request)
    with store.db._get_connection(write=True) as conn:
        translate(store.require_project,conn,user,project)
        conn.execute('INSERT OR REPLACE INTO access_notification_routes VALUES (?,?,?,?,?,?)',
            (project,int(body.enabled),body.corp_id.strip(),body.agent_id,body.secret_env,body.public_base_url.rstrip('/')))
        store.audit(conn,user['id'],project,'notification.route.update',project,dict(enabled=body.enabled))
    return dict(saved=True,secret_value_stored=False)


class BindingBody(BaseModel):
    user_id:str
    corp_id:str=Field(min_length=1,max_length=100)
    provider_user_id:str=Field(pattern=r'^[a-zA-Z0-9_@.\-]{1,64}$')


@router.put('/admin/projects/{project}/notification-bindings')
def notification_binding(project:str,body:BindingBody,request:Request,user=Depends(require_admin)):
    import sqlite3
    if body.provider_user_id.lower()=='@all':raise HTTPException(422,'individual_member_required')
    store=store_for(request)
    try:
        with store.db._get_connection(write=True) as conn:
            if not conn.execute('SELECT 1 FROM access_memberships WHERE user_id=? AND project_id=?',(body.user_id,project)).fetchone():
                raise HTTPException(422,'membership_required_before_binding')
            # UPSERT must never delete another employee's UNIQUE binding.
            conn.execute('''INSERT INTO access_notification_bindings VALUES (?,?,?,?)
                ON CONFLICT(user_id,project_id) DO UPDATE SET corp_id=excluded.corp_id,provider_user_id=excluded.provider_user_id''',
                (body.user_id,project,body.corp_id.strip(),body.provider_user_id))
            store.audit(conn,user['id'],project,'notification.binding.update',body.user_id)
    except sqlite3.IntegrityError:raise HTTPException(409,'provider_identity_already_bound')
    return dict(saved=True)


@router.post('/admin/notifications/{identifier}/retry')
def retry_notification(identifier:str,request:Request,user=Depends(require_admin)):
    import time
    store=store_for(request)
    with store.db._get_connection(write=True) as conn:
        job=conn.execute('SELECT * FROM access_notifications WHERE id=?',(identifier,)).fetchone()
        if not job:raise HTTPException(404,'notification_not_found')
        if job['status'] not in {'blocked','failed','uncertain'}:raise HTTPException(409,'notification_not_retryable')
        if not job['user_id']:
            alarm=conn.execute('SELECT status FROM alarms WHERE id=?',(job['alarm_id'],)).fetchone()
            if not alarm or alarm['status']!='pending':raise HTTPException(409,'alarm_already_handled')
            recipients=conn.execute('''SELECT m.user_id FROM access_memberships m JOIN access_users u ON u.id=m.user_id
                WHERE m.project_id=? AND m.on_duty=1 AND m.notify_enabled=1 AND m.role!='viewer' AND u.is_active=1'''+
                (" AND m.role='manager'" if job['kind']=='escalation' else ''),(job['project_id'],)).fetchall()
            if not recipients:raise HTTPException(409,'assign_on_duty_recipient_before_redispatch')
            import uuid
            for recipient in recipients:
                conn.execute('''INSERT OR IGNORE INTO access_notifications(id,alarm_id,project_id,user_id,kind,available_at,created_at)
                    VALUES (?,?,?,?,?,?,?)''',(uuid.uuid4().hex,job['alarm_id'],job['project_id'],recipient['user_id'],job['kind'],time.time(),time.time()))
            conn.execute("UPDATE access_notifications SET status='redispatched',reason='recipients_assigned' WHERE id=?",(identifier,))
            store.audit(conn,user['id'],job['project_id'],'notification.redispatch',identifier)
            return dict(queued=True)
        # Explicit operator review is required for uncertain delivery.
        conn.execute("UPDATE access_notifications SET status='queued',attempts=0,reason='',available_at=? WHERE id=?",(time.time(),identifier))
        store.audit(conn,user['id'],job['project_id'],'notification.manual_retry',identifier,dict(previous_status=job['status']))
    return dict(queued=True)


def project_scope(request,user,project):
    store=store_for(request)
    with store.db._get_connection() as conn:translate(store.require_project,conn,user,project)
    return store


@router.get('/projects/{project}/elevators')
def list_elevators(project:str,request:Request,user=Depends(require_staff)):
    store=project_scope(request,user,project)
    with store.db._get_connection() as conn:
        # Never export RTSP credentials, IP, full configuration or calibration.
        items=[dict(r) for r in conn.execute('''SELECT e.id,e.name,e.location,e.building,e.floor,e.state
            FROM elevators e JOIN access_elevator_projects p ON p.elevator_id=e.id
            WHERE p.project_id=? AND e.is_active=1 ORDER BY e.name''',(project,))]
    runtime=get_runtime_optional(request)
    service=getattr(runtime,'elevator_service',None)
    if service:
        for item in items:
            device=service.get_elevator(item['id'])
            if device:item['state']=device.state.value
    return dict(items=items)


def public_alarm(row):
    data={key:row[key] for key in ('id','elevator_id','elevator_name','alarm_type','level','status',
        'description','location','occurred_at','resolved_at','handler','handle_note')}
    data.update(project_id=row['project_id'],case_state=row['case_state'] or
                {'pending':'waiting','handling':'legacy_handling','resolved':'resolved','closed':'closed'}.get(row['status'],'waiting'),
                claimant_id=row['claimant_id'] or '',version=row['version'] or 0,is_simulation=bool(row['is_simulation']))
    priority=alarm_priority(row['alarm_type'],row['level'])
    data.update(priority=priority,priority_label=PRIORITY_LABELS[priority])
    return data


ALARM_QUERY='''SELECT a.*,p.project_id,c.state AS case_state,c.claimant_id,c.version,c.timeline_json,s.alarm_id AS is_simulation
    FROM alarms a JOIN access_alarm_projects p ON p.alarm_id=a.id
    LEFT JOIN access_cases c ON c.alarm_id=a.id LEFT JOIN access_simulations s ON s.alarm_id=a.id'''


@router.get('/projects/{project}/alarms')
def list_alarms(project:str,request:Request,status:str='',limit:int=50,before:str='',mine:bool=False,user=Depends(require_staff)):
    store=project_scope(request,user,project)
    if status not in {'','pending','handling','resolved','closed'}:raise HTTPException(422,'invalid_alarm_status')
    limit=max(1,min(limit,100))
    clauses=['p.project_id=?'];args=[project]
    if status:clauses.append('a.status=?');args.append(status)
    if mine:clauses.append('c.claimant_id=?');args.append(user['id'])
    if before:
        if '|' in before:
            stamp,identifier=before.rsplit('|',1)
            clauses.append('(a.occurred_at<? OR (a.occurred_at=? AND a.id<?))');args.extend([stamp,stamp,identifier])
        else:clauses.append('a.occurred_at<?');args.append(before)
    with store.db._get_connection() as conn:
        rows=conn.execute(ALARM_QUERY+' WHERE '+' AND '.join(clauses)+' ORDER BY a.occurred_at DESC,a.id DESC LIMIT ?',(*args,limit)).fetchall()
        counts={r['status']:r['n'] for r in conn.execute('''SELECT a.status,COUNT(*) AS n FROM alarms a
            JOIN access_alarm_projects p ON p.alarm_id=a.id WHERE p.project_id=? GROUP BY a.status''',(project,))}
    return dict(items=[public_alarm(row) for row in rows],counts=counts,
        next_cursor=(rows[-1]['occurred_at']+'|'+rows[-1]['id']) if len(rows)==limit else '')


def authorized_alarm(request,user,identifier):
    store=store_for(request)
    with store.db._get_connection() as conn:
        row=conn.execute(ALARM_QUERY+' WHERE a.id=?',(identifier,)).fetchone()
        if not row:raise HTTPException(404,'resource_not_found')
        translate(store.require_project,conn,user,row['project_id'])
        return dict(row)


@router.get('/alarms/{identifier}')
def alarm_detail(identifier:str,request:Request,user=Depends(require_staff)):
    row=authorized_alarm(request,user,identifier)
    evidence=mobile_evidence(row,evidence_root(request))
    with store_for(request).db._get_connection() as conn:
        orders=[dict(r) for r in conn.execute('SELECT id,status,assignee_name,updated_at FROM work_orders WHERE alarm_id=?',(identifier,))]
        receipts=receipt_summary(conn,row,user)
    return {**public_alarm(row), 'timeline':json.loads(row['timeline_json'] or '[]'),
        'image_count':evidence['image_count'],'video':evidence['video'],'capture':evidence['capture'],
        'evidence':evidence,'work_orders':orders,'receipt':receipts}


@router.post('/alarms/{identifier}/confirm-receipt')
def confirm_receipt(identifier:str,request:Request,user=Depends(require_staff)):
    store=store_for(request)
    def confirm():
        with store.db._get_connection(write=True) as conn:
            conn.execute('BEGIN IMMEDIATE')
            return confirm_receipt_conn(store,conn,user,identifier)
    return translate(confirm)


@router.get('/alarms/{identifier}/evidence')
def alarm_evidence(identifier:str,request:Request,user=Depends(require_staff)):
    row=authorized_alarm(request,user,identifier)
    return mobile_evidence(row,evidence_root(request))


@router.get('/alarms/{identifier}/images/{index}')
def alarm_image(identifier:str,index:int,request:Request,user=Depends(require_staff)):
    row=authorized_alarm(request,user,identifier)
    images=json_value(row['images'],list)
    if not 0<=index<len(images):raise HTTPException(404,'image_not_found')
    return media_response(request,images[index],'image')


@router.get('/alarms/{identifier}/video')
def alarm_video(identifier:str,request:Request,user=Depends(require_staff)):
    row=authorized_alarm(request,user,identifier)
    video=json_value(row['extra_data'],dict).get('event_video') or {}
    if not isinstance(video,dict):raise HTTPException(404,'video_not_available')
    if not video.get('success'):raise HTTPException(404,'video_not_available')
    return media_response(request,video.get('path',''),'video/mp4')


def evidence_root(request):
    runtime=get_runtime_optional(request)
    return Path(runtime.runtime_root or Path(store_for(request).db.db_path).resolve().parent.parent)


def media_response(request,reference,kind):
    path=evidence_path(evidence_root(request),reference,image=kind=='image')
    if not path:raise HTTPException(404,'media_not_found')
    if kind=='image':kind=IMAGE_TYPES[path.suffix.lower()]
    return FileResponse(path,media_type=kind,headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})


class ActionBody(BaseModel):
    action:str
    note:str=Field(default='',max_length=2000)
    version:int=Field(ge=0)


class TransferBody(BaseModel):
    target_id:str=Field(min_length=1,max_length=80)
    note:str=Field(min_length=1,max_length=2000)
    version:int=Field(ge=0)


@router.get('/alarms/{identifier}/transfer-candidates')
def transfer_candidates(identifier:str,request:Request,user=Depends(require_case_operator)):
    from ..services.project_case_operations import case_candidates
    return dict(items=translate(case_candidates,store_for(request),user,identifier))


@router.post('/alarms/{identifier}/transfer')
def transfer(identifier:str,body:TransferBody,request:Request,user=Depends(require_case_operator)):
    from ..services.project_case_operations import transfer_case
    return translate(transfer_case,store_for(request),user,identifier,body.target_id,body.note,body.version)


@router.post('/alarms/{identifier}/actions')
def case_action(identifier:str,body:ActionBody,request:Request,user=Depends(require_staff)):
    result=translate(store_for(request).case_action,user,identifier,body.action,body.note,body.version)
    return result


@router.get('/projects/{project}/notifications')
def my_notifications(project:str,request:Request,user=Depends(require_staff)):
    store=project_scope(request,user,project)
    with store.db._get_connection() as conn:
        rows=conn.execute('''SELECT n.id,n.alarm_id,n.status,n.reason,n.message_id,n.kind,a.elevator_name,a.alarm_type,a.occurred_at,a.status AS alarm_status
            FROM access_notifications n JOIN alarms a ON a.id=n.alarm_id
            WHERE n.project_id=? AND n.user_id=? ORDER BY n.available_at DESC LIMIT 100''',(project,user['id'])).fetchall()
    return dict(items=[dict(row) for row in rows])
