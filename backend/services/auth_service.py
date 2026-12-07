"""
Minimal auth helpers built around the shared operator token.
"""

import hmac
import threading
from fastapi import Header, HTTPException, Request

from ..runtime_context import get_runtime_optional, set_runtime_component


_rbac_init_lock = threading.Lock()


def get_or_create_admin_rbac_service(target):
    if target is None:
        return None
    app = getattr(target, "app", target)
    state = getattr(app, "state", None)
    if state is not None:
        svc = getattr(state, "admin_rbac_service", None)
        if svc is not None:
            return svc
    runtime = get_runtime_optional(target)
    db_path = getattr(getattr(runtime, "db_service", None), "db_path", None)
    if not db_path:
        return None
    with _rbac_init_lock:
        if state is not None:
            svc = getattr(state, "admin_rbac_service", None)
            if svc is not None:
                return svc
        from .admin_rbac_service import AdminRbacService

        svc = AdminRbacService(str(db_path))
        if state is not None:
            state.admin_rbac_service = svc
        return svc


def set_auth_config(config):
    set_runtime_component("system_config", config)


def get_auth_config(request: Request | None = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.system_config is not None:
        return runtime.system_config
    return None


def is_auth_enabled(config) -> bool:
    return bool(config and getattr(config, "auth_enabled", False))


def get_expected_operator_token(config) -> str:
    return str(getattr(config, "operator_token", "") or "")


def _extract_admin_session_token(request: Request | None) -> str:
    if request is None:
        return ""
    explicit = request.headers.get("x-admin-session", "").strip()
    if explicit:
        return explicit
    auth_header = request.headers.get("authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def get_active_admin_session(request: Request | None):
    if request is None:
        return None
    token = _extract_admin_session_token(request)
    if not token:
        return None
    rbac_service = get_or_create_admin_rbac_service(request)
    if rbac_service is None:
        return None
    return rbac_service.verify_session(token)


def is_operator_token_valid(config, operator_token: str | None) -> bool:
    if not is_auth_enabled(config):
        return True

    expected_token = get_expected_operator_token(config)
    if not expected_token or not operator_token:
        return False
    return hmac.compare_digest(str(operator_token), str(expected_token))


def build_auth_status(
    config,
    operator_token: str | None = None,
    *,
    admin_session: dict | None = None,
) -> dict:
    if admin_session:
        can_write = bool(admin_session.get("permissions", {}).get("write"))
        return {
            "auth_enabled": is_auth_enabled(config),
            "authenticated": True,
            "write_access": can_write,
            "mode": f"rbac:{admin_session.get('role', 'auditor')}",
            "role": admin_session.get("role", "auditor"),
            "username": admin_session.get("username", ""),
            "display_name": admin_session.get("display_name", ""),
        }

    if not is_auth_enabled(config):
        return {
            "auth_enabled": False,
            "authenticated": True,
            "write_access": True,
            "mode": "open_write",
        }

    authenticated = is_operator_token_valid(config, operator_token)
    return {
        "auth_enabled": True,
        "authenticated": authenticated,
        "write_access": authenticated,
        "mode": "authenticated" if authenticated else "read_only",
    }


def require_write_access(request: Request = None, x_operator_token: str | None = Header(default=None)):
    raw_admin_token = _extract_admin_session_token(request)
    if raw_admin_token:
        admin_session = get_active_admin_session(request)
        if admin_session is None:
            raise HTTPException(status_code=401, detail="invalid_admin_session")
        if not admin_session.get("permissions", {}).get("write"):
            raise HTTPException(status_code=403, detail="insufficient_role")
        return

    config = get_auth_config(request)
    if not is_auth_enabled(config):
        return

    expected_token = get_expected_operator_token(config)
    if not expected_token:
        raise HTTPException(status_code=503, detail="operator_token_not_configured")

    if not is_operator_token_valid(config, x_operator_token):
        raise HTTPException(status_code=401, detail="invalid_operator_token")


def require_super_admin_access(request: Request = None, x_operator_token: str | None = Header(default=None)):
    raw_admin_token = _extract_admin_session_token(request)
    if raw_admin_token:
        admin_session = get_active_admin_session(request)
        if admin_session is None:
            raise HTTPException(status_code=401, detail="invalid_admin_session")
        if admin_session.get("role") != "super_admin":
            raise HTTPException(status_code=403, detail="super_admin_required")
        return
    require_write_access(request=request, x_operator_token=x_operator_token)
