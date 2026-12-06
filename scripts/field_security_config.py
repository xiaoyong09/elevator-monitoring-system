from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import MutableMapping


ALLOW_OPEN_WRITE_ENV = "ELEVATOR_MONITOR_ALLOW_OPEN_WRITE"
OPERATOR_TOKEN_ENV = "ELEVATOR_MONITOR_OPERATOR_TOKEN"

_TRUE_VALUES = {"1", "true", "yes", "on"}


def env_flag_enabled(value: str | None) -> bool:
    return str(value or "").strip().lower() in _TRUE_VALUES


def development_open_write_allowed(environ: MutableMapping[str, str] | None = None) -> bool:
    env = environ if environ is not None else os.environ
    return env_flag_enabled(env.get(ALLOW_OPEN_WRITE_ENV))


def generate_operator_token() -> str:
    return secrets.token_urlsafe(24)


def apply_write_protection_defaults(
    payload: MutableMapping[str, object],
    *,
    environ: MutableMapping[str, str] | None = None,
) -> bool:
    """Harden field configs while keeping an explicit development escape hatch."""

    env = environ if environ is not None else os.environ
    changed = False

    if development_open_write_allowed(env):
        if payload.get("auth_enabled") is not False:
            payload["auth_enabled"] = False
            changed = True
        return changed

    if payload.get("auth_enabled") is not True:
        payload["auth_enabled"] = True
        changed = True

    configured_token = str(env.get(OPERATOR_TOKEN_ENV) or payload.get("operator_token") or "").strip()
    if not configured_token:
        configured_token = generate_operator_token()

    if payload.get("operator_token") != configured_token:
        payload["operator_token"] = configured_token
        changed = True

    return changed


def apply_write_protection_defaults_to_config(
    config,
    *,
    environ: MutableMapping[str, str] | None = None,
) -> bool:
    env = environ if environ is not None else os.environ
    changed = False

    if development_open_write_allowed(env):
        if getattr(config, "auth_enabled", False) is not False:
            config.auth_enabled = False
            changed = True
        return changed

    if getattr(config, "auth_enabled", False) is not True:
        config.auth_enabled = True
        changed = True

    configured_token = str(env.get(OPERATOR_TOKEN_ENV) or getattr(config, "operator_token", "") or "").strip()
    if not configured_token:
        configured_token = generate_operator_token()

    if getattr(config, "operator_token", "") != configured_token:
        config.operator_token = configured_token
        changed = True

    return changed


def harden_runtime_config_file(config_path: Path | str) -> bool:
    path = Path(config_path)
    try:
        # Windows PowerShell 5.1 writes UTF-8 files with a BOM by default.
        # Field packages must accept either UTF-8 representation.
        payload = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    except (json.JSONDecodeError, OSError):
        payload = {}

    if not isinstance(payload, dict):
        payload = {}

    changed = apply_write_protection_defaults(payload)
    if changed or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return changed
