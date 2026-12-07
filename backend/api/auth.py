"""
Shared-token auth status and login routes.
"""

from fastapi import APIRouter, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from ..services.project_access_guard import access_store,SESSION_COOKIE
from ..services.project_access import token_hash
from pydantic import BaseModel

from ..services.auth_service import (
    _extract_admin_session_token,
    build_auth_status,
    get_active_admin_session,
    get_auth_config,
    get_expected_operator_token,
    get_or_create_admin_rbac_service,
    is_auth_enabled,
    is_operator_token_valid,
)


router = APIRouter(prefix="/api/auth", tags=["认证"])


class LoginRequest(BaseModel):
    operator_token: str = ""


class AuthStatusResponse(BaseModel):
    auth_enabled: bool
    authenticated: bool
    write_access: bool
    mode: str
    role: str | None = None
    username: str | None = None
    display_name: str | None = None


@router.get("/status", response_model=AuthStatusResponse)
async def get_auth_status(request: Request, x_operator_token: str | None = Header(default=None)):
    config = get_auth_config(request)
    admin_session = await run_in_threadpool(get_active_admin_session, request)
    return build_auth_status(
        config,
        x_operator_token,
        admin_session=admin_session,
    )


@router.post("/login", response_model=AuthStatusResponse)
async def login(payload: LoginRequest, request: Request, response: Response):
    from .project_access import same_origin
    same_origin(request)
    config = get_auth_config(request)
    if not is_auth_enabled(config):
        return build_auth_status(config)

    expected_token = get_expected_operator_token(config)
    if not expected_token:
        raise HTTPException(status_code=503, detail="operator_token_not_configured")

    if not is_operator_token_valid(config, payload.operator_token):
        raise HTTPException(status_code=401, detail="invalid_operator_token")

    store=access_store(request)
    if store:
        token,csrf=store.new_session('__owner__',token_hash(expected_token))
        response.set_cookie(SESSION_COOKIE,token,httponly=True,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')
        response.set_cookie('elevator_staff_csrf',csrf,secure=request.url.scheme=='https',samesite='lax',max_age=8*3600,path='/')

    return build_auth_status(config, payload.operator_token)


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
):
    from .project_access import same_origin
    same_origin(request)
    rbac_service = get_or_create_admin_rbac_service(request)
    admin_token = _extract_admin_session_token(request)
    if rbac_service and admin_token:
        await run_in_threadpool(rbac_service.logout, admin_token)
    store=access_store(request)
    if store:store.logout(request.cookies.get(SESSION_COOKIE,''))
    response.delete_cookie(SESSION_COOKIE,path='/')
    response.delete_cookie('elevator_staff_csrf',path='/')
    return {"logged_out": True}
