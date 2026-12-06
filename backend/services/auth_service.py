"""
Minimal auth helpers built around the shared operator token.
"""

from fastapi import Header, HTTPException, Request

from ..runtime_context import get_runtime_optional, set_runtime_component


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


def is_operator_token_valid(config, operator_token: str | None) -> bool:
    if not is_auth_enabled(config):
        return True

    expected_token = get_expected_operator_token(config)
    if not expected_token:
        return False
    return operator_token == expected_token


def build_auth_status(config, operator_token: str | None = None) -> dict:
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
    config = get_auth_config(request)
    if not is_auth_enabled(config):
        return

    expected_token = get_expected_operator_token(config)
    if not expected_token:
        raise HTTPException(status_code=503, detail="operator_token_not_configured")

    if not is_operator_token_valid(config, x_operator_token):
        raise HTTPException(status_code=401, detail="invalid_operator_token")
