"""
Shared-token auth status and login routes.
"""

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel

from ..services.auth_service import (
    build_auth_status,
    get_auth_config,
    get_expected_operator_token,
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


@router.get("/status", response_model=AuthStatusResponse)
async def get_auth_status(request: Request, x_operator_token: str | None = Header(default=None)):
    config = get_auth_config(request)
    return build_auth_status(config, x_operator_token)


@router.post("/login", response_model=AuthStatusResponse)
async def login(payload: LoginRequest, request: Request):
    config = get_auth_config(request)
    if not is_auth_enabled(config):
        return build_auth_status(config)

    expected_token = get_expected_operator_token(config)
    if not expected_token:
        raise HTTPException(status_code=503, detail="operator_token_not_configured")

    if not is_operator_token_valid(config, payload.operator_token):
        raise HTTPException(status_code=401, detail="invalid_operator_token")

    return build_auth_status(config, payload.operator_token)


@router.post("/logout")
async def logout():
    return {"logged_out": True}
