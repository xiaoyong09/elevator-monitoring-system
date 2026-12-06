from __future__ import annotations

from datetime import datetime, time
import json
import os
from pathlib import Path
import threading
from typing import Any


_AUDIT_FILENAME = "audit.log"
_AUDIT_LOCK = threading.Lock()
_SENSITIVE_CONFIG_FIELDS = {
    "operator_token",
    "push_webhook",
    "wechat_app_secret",
}
_ACTION_SEARCH_ALIASES = {
    "config.update": ("系统配置更新", "配置更新"),
    "monitor.start": ("启动监控", "监控启动"),
    "monitor.stop": ("停止监控", "监控停止"),
    "alarm.start_handle": ("报警开始处理", "开始处理报警"),
    "alarm.resolve": ("报警已解决", "解决报警"),
    "alarm.close": ("报警关闭", "关闭报警"),
    "work_order.create": ("工单创建", "自动建单"),
    "work_order.assign": ("工单分派", "责任人分派"),
    "work_order.dispatch": ("工单通知", "派单通知"),
    "work_order.remind": ("工单催办", "超时提醒"),
    "work_order.note": ("处理备注", "工单备注"),
    "work_order.update_status": ("工单状态更新", "工单状态流转"),
    "elevator_lifecycle.create": ("生命周期创建", "新增生命周期记录"),
    "elevator_lifecycle.update": ("生命周期更新", "更新生命周期记录"),
    "elevator_lifecycle.delete": ("生命周期删除", "删除生命周期记录"),
}


def _parse_datetime_filter(value: Any | None, *, is_end: bool = False) -> datetime | None:
    normalized = str(value or "").strip()
    if not normalized:
        return None

    if len(normalized) == 10:
        try:
            day = datetime.strptime(normalized, "%Y-%m-%d").date()
        except ValueError:
            return None
        return datetime.combine(day, time.max if is_end else time.min)

    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def _resolve_config_path(system_config=None) -> Path:
    config_path = getattr(system_config, "_config_path", None) if system_config is not None else None
    if config_path:
        return Path(config_path).resolve()

    env_path = os.environ.get("ELEVATOR_MONITOR_CONFIG_PATH")
    if env_path:
        return Path(env_path).resolve()

    return (Path.cwd() / "config" / "system.json").resolve()


def _resolve_runtime_root(system_config=None) -> Path:
    config_path = _resolve_config_path(system_config)
    if config_path.parent.name.lower() == "config":
        return config_path.parent.parent
    return config_path.parent


def _resolve_log_dir(system_config) -> Path:
    configured = Path(getattr(system_config, "log_path", "./logs") or "./logs")
    if configured.is_absolute():
        return configured
    return (_resolve_runtime_root(system_config) / configured).resolve()


def _build_actor(request, system_config) -> dict[str, Any]:
    client = getattr(request, "client", None) if request is not None else None
    headers = getattr(request, "headers", {}) if request is not None else {}

    return {
        "mode": "shared_token" if bool(getattr(system_config, "auth_enabled", False)) else "open_write",
        "client_host": getattr(client, "host", "") or "",
        "token_present": bool(headers.get("x-operator-token")),
    }


def append_audit_event(
    system_config,
    *,
    request,
    action: str,
    result: str = "success",
    resource_type: str,
    resource_id: str,
    resource_name: str = "",
    details: dict[str, Any] | None = None,
    timestamp: Any | None = None,
) -> Path:
    log_dir = _resolve_log_dir(system_config)
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / _AUDIT_FILENAME

    payload = {
        "timestamp": timestamp.isoformat() if hasattr(timestamp, "isoformat") else (timestamp or datetime.now().isoformat()),
        "action": action,
        "result": str(result or "success"),
        "resource_type": resource_type,
        "resource_id": resource_id,
        "resource_name": resource_name,
        "actor": _build_actor(request, system_config),
        "details": details or {},
    }

    with _AUDIT_LOCK:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False))
            handle.write("\n")

    return log_path


def read_audit_events(
    system_config,
    *,
    limit: int = 200,
    action: str = "",
    resource_type: str = "",
    resource_id: str = "",
    query: str = "",
    start_date: str = "",
    end_date: str = "",
) -> list[dict[str, Any]]:
    log_path = _resolve_log_dir(system_config) / _AUDIT_FILENAME
    if not log_path.exists():
        return []

    normalized_action = str(action or "").strip().lower()
    normalized_resource_type = str(resource_type or "").strip().lower()
    normalized_resource_id = str(resource_id or "").strip().lower()
    normalized_query = str(query or "").strip().lower()
    start_dt = _parse_datetime_filter(start_date, is_end=False)
    end_dt = _parse_datetime_filter(end_date, is_end=True)
    safe_limit = max(1, min(int(limit or 200), 500))

    matched_events: list[dict[str, Any]] = []
    for line in reversed(log_path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue

        payload_action = str(payload.get("action", "")).strip().lower()
        payload_resource_type = str(payload.get("resource_type", "")).strip().lower()
        payload_resource_id = str(payload.get("resource_id", "")).strip().lower()
        payload_timestamp = _parse_datetime_filter(payload.get("timestamp"))
        if normalized_action and not payload_action.startswith(normalized_action):
            continue
        if normalized_resource_type and payload_resource_type != normalized_resource_type:
            continue
        if normalized_resource_id and payload_resource_id != normalized_resource_id:
            continue
        if start_dt and (payload_timestamp is None or payload_timestamp < start_dt):
            continue
        if end_dt and (payload_timestamp is None or payload_timestamp > end_dt):
            continue
        if normalized_query:
            search_aliases = " ".join(_ACTION_SEARCH_ALIASES.get(payload_action, ()))
            haystack = f"{json.dumps(payload, ensure_ascii=False)} {search_aliases}".lower()
            if normalized_query not in haystack:
                continue

        matched_events.append(payload)
        if len(matched_events) >= safe_limit:
            break

    return matched_events


def summarize_config_changes(changed_fields: list[str]) -> dict[str, Any]:
    changed_fields = sorted(dict.fromkeys(changed_fields))
    sensitive_fields = [field for field in changed_fields if field in _SENSITIVE_CONFIG_FIELDS]
    return {
        "changed_fields": changed_fields,
        "sensitive_fields": sensitive_fields,
    }
