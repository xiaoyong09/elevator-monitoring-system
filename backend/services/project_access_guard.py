"""Keep employee sessions off legacy unscoped endpoints, including WebSockets."""
import hmac
from http.cookies import SimpleCookie

from starlette.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.websockets import WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from ..runtime_context import get_runtime_optional
from .auth_service import get_or_create_admin_rbac_service
from .project_access import token_hash

SESSION_COOKIE='elevator_staff_session'
PUBLIC_API={
    '/api/access/login',
    '/api/auth/login',
    '/api/auth/status',
    '/api/commercial/rbac/login',
    '/api/commercial/fleet/heartbeat',
    '/api/mcp',
    '/api/system/health',
}


def access_store(target):
    runtime=get_runtime_optional(target)
    return getattr(getattr(runtime,'db_service',None),'project_access',None)


def owner_token(target):
    runtime=get_runtime_optional(target)
    return str(getattr(getattr(runtime,'system_config',None),'operator_token','') or '')


def header_is_owner(target,headers):
    expected=owner_token(target)
    actual=headers.get('x-operator-token','')
    return bool(expected and actual and hmac.compare_digest(expected.encode(),actual.encode()))


def header_is_rbac_admin(target,headers):
    token=headers.get('x-admin-session','').strip()
    if not token:
        auth_header=headers.get('authorization','').strip()
        if auth_header.lower().startswith('bearer '):
            token=auth_header[7:].strip()
    if not token:
        return False
    rbac_svc=get_or_create_admin_rbac_service(target)
    if rbac_svc is None:
        return False
    return bool(rbac_svc.verify_session(token))


class ProjectAccessGuard:
    def __init__(self,app):self.app=app

    async def __call__(self,scope,receive,send):
        if scope['type'] not in {'http','websocket'}:
            return await self.app(scope,receive,send)
        application=scope.get('app')
        store=access_store(application)
        if not store:
            return await self.app(scope,receive,send)
        headers=Headers(scope=scope)
        cookies=SimpleCookie()
        try:cookies.load(headers.get('cookie',''))
        except Exception:pass
        token=cookies[SESSION_COOKIE].value if SESSION_COOKIE in cookies else ''
        user=await run_in_threadpool(store.identity,token,owner_token(application))
        is_rbac_admin=await run_in_threadpool(header_is_rbac_admin,application,headers)
        header_admin=header_is_owner(application,headers) or is_rbac_admin
        admin=header_admin or bool(user and user['is_admin'])
        path=scope['path']
        if scope['type']=='websocket':
            if store.isolation_enabled() and not admin:
                return await send({'type':'websocket.close','code':4403})
            async def guarded_send(message):
                # Recheck on every send: also covers sockets opened before
                # enrollment and sessions revoked while a socket is open.
                if message['type']!='websocket.send':return await send(message)
                current=await run_in_threadpool(store.identity,token,owner_token(application))
                is_rbac_admin=await run_in_threadpool(header_is_rbac_admin,application,headers)
                allowed=header_is_owner(application,headers) or is_rbac_admin or bool(current and current['is_admin'])
                if message['type']=='websocket.send' and store.isolation_enabled() and not allowed:
                    await send({'type':'websocket.close','code':4403})
                    raise WebSocketDisconnect(4403)
                await send(message)
            try:
                return await self.app(scope,receive,guarded_send)
            except WebSocketDisconnect:
                return
        if path.startswith('/api/access/') or path in PUBLIC_API:
            async def private_send(message):
                if message['type']=='http.response.start' and path.startswith('/api/access/'):
                    message['headers']=[(k,v) for k,v in message.get('headers',[]) if k.lower()!=b'cache-control']+[(b'cache-control',b'no-store')]
                await send(message)
            return await self.app(scope,receive,private_send)
        if store.isolation_enabled() and path.startswith('/api/') and not admin:
            return await JSONResponse({'detail':'use_project_scoped_mobile_api'},status_code=403 if user else 401)(scope,receive,send)
        if store.isolation_enabled() and scope['method'] in {'POST','PUT','PATCH','DELETE'} and admin and not header_admin:
            from urllib.parse import urlparse
            origin=headers.get('origin')
            parsed=urlparse(origin) if origin else None
            csrf=headers.get('x-staff-csrf','')
            if (parsed and (parsed.netloc!=headers.get('host') or parsed.scheme!=scope.get('scheme'))) or not csrf or not hmac.compare_digest(token_hash(csrf),user['csrf_hash']):
                return await JSONResponse({'detail':'staff_csrf_required'},status_code=403)(scope,receive,send)
        if store.isolation_enabled() and scope['method'] in {'POST','PUT','PATCH','DELETE'} and not path.startswith('/api/access/'):
            import re
            alarm_match=re.fullmatch(r'/api/alarms/([^/]+)/(start-handle|resolve|close)',path)
            order_match=re.fullmatch(r'/api/work-orders/([^/]+)/(assign|status|notes|remind)',path)
            if alarm_match or order_match:
                def _has_active_case():
                    with store.db._get_connection() as conn:
                        identifier=alarm_match[1] if alarm_match else None
                        if order_match:
                            order=conn.execute('SELECT alarm_id FROM work_orders WHERE id=?',(order_match[1],)).fetchone()
                            identifier=order['alarm_id'] if order else None
                        return conn.execute("SELECT 1 FROM access_cases WHERE alarm_id=? AND state!='waiting'",(identifier,)).fetchone()
                case=await run_in_threadpool(_has_active_case)
                if case:
                    return await JSONResponse({'detail':'此报警已进入手机端处置流程，请在员工手机端继续处理或由项目主管复核。'},status_code=409)(scope,receive,send)
        return await self.app(scope,receive,send)
