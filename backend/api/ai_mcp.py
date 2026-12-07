"""FastAPI endpoints for AI LLM/VLM integration and Direction-A MCP Server (/api/ai/*, /api/mcp*)."""

from __future__ import annotations

import hmac
import json
from pathlib import Path
import re
import secrets
import threading
import time
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from .alarms import _resolve_alarm_image_path
from ..models.alarm import AlarmStatus, AlarmType
from ..runtime_context import get_runtime_optional
from ..services.ai_auto_config_service import (
    _execute_agent_tool,
    auto_draw_elevator_rois,
    auto_provision_elevator,
    capture_elevator_snapshot_payload,
    run_config_agent,
)
from ..services.ai_llm_service import AiLlmService
from ..services.audit_service import append_audit_event, read_audit_events
from ..services.auth_service import (
    get_active_admin_session,
    get_auth_config,
    is_auth_enabled,
    is_operator_token_valid,
    require_write_access,
)
from ..services.mcp_server_service import (
    MCP_RESOURCE_CATALOG,
    MCP_SUPPORTED_PROTOCOLS,
    McpServerService,
    redact_stream_url,
)
from ..services.storage_maintenance_service import StorageMaintenanceService


router = APIRouter(tags=["AI 大模型与 MCP"])
_service_init_lock = threading.Lock()


def _runtime_root_from_target(target: Any) -> Path:
    runtime = get_runtime_optional(target)
    if runtime and getattr(runtime, "runtime_root", None):
        return Path(runtime.runtime_root)
    return Path(__file__).resolve().parents[2]


def _get_vault(target: Any):
    app = getattr(target, "app", target)
    return getattr(getattr(app, "state", None), "secret_vault", None)


def _get_service(target: Any, attr: str, factory):
    app = getattr(target, "app", target)
    state = getattr(app, "state", None)
    svc = getattr(state, attr, None) if state is not None else None
    if svc is not None:
        return svc
    with _service_init_lock:
        svc = getattr(state, attr, None) if state is not None else None
        if svc is not None:
            return svc
        svc = factory(target)
        if state is not None:
            setattr(state, attr, svc)
        return svc


def _llm_svc(target: Any) -> AiLlmService:
    return _get_service(
        target,
        "ai_llm_service",
        lambda req: AiLlmService(_runtime_root_from_target(req), vault=_get_vault(req)),
    )


def _mcp_svc(target: Any) -> McpServerService:
    return _get_service(
        target,
        "mcp_server_service",
        lambda req: McpServerService(_runtime_root_from_target(req), vault=_get_vault(req)),
    )


def _storage_svc(target: Any) -> StorageMaintenanceService:
    runtime = get_runtime_optional(target)
    db_path = getattr(getattr(runtime, "db_service", None), "db_path", None)
    config_path = getattr(runtime, "config_path", None)
    return _get_service(
        target,
        "storage_maintenance_service",
        lambda req: StorageMaintenanceService(
            _runtime_root_from_target(req),
            db_path=str(db_path) if db_path else None,
            config_path=config_path,
        ),
    )


def _fleet_svc(target: Any):
    app = getattr(target, "app", target)
    state = getattr(app, "state", None)
    return getattr(state, "fleet_ops_service", None)


def _license_svc(target: Any):
    app = getattr(target, "app", target)
    state = getattr(app, "state", None)
    return getattr(state, "license_service", None)


# ---------- Schemas ----------
class AiLlmConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    provider: Optional[str] = Field(default=None, max_length=64)
    base_url: Optional[str] = Field(default=None, max_length=500)
    api_key: Optional[str] = Field(default=None, max_length=500)
    clear_api_key: bool = False
    model: Optional[str] = Field(default=None, max_length=200)
    vision_model: Optional[str] = Field(default=None, max_length=200)
    temperature: Optional[float] = Field(default=None, ge=0.0, le=1.5)
    max_tokens: Optional[int] = Field(default=None, ge=64, le=8192)
    timeout_seconds: Optional[float] = Field(default=None, ge=3.0, le=120.0)
    system_prompt: Optional[str] = Field(default=None, max_length=2000)


class AiLlmTestRequest(BaseModel):
    base_url: Optional[str] = Field(default=None, max_length=500)
    api_key: Optional[str] = Field(default=None, max_length=500)
    clear_api_key: bool = False
    model: Optional[str] = Field(default=None, max_length=200)
    timeout_seconds: Optional[float] = Field(default=None, ge=3.0, le=120.0)


class AssistantHistoryItem(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=2000)


class AssistantChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    include_live_context: bool = True
    history: list[AssistantHistoryItem] = Field(default_factory=list)


class AnalyzeAlarmRequest(BaseModel):
    include_snapshot: bool = True


class AgentExecuteRequest(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=3000)
    mode: str = Field(default="auto", pattern="^(auto|plan)$")
    history: list[AssistantHistoryItem] = Field(default_factory=list)


class AutoRoiRequest(BaseModel):
    apply: bool = True
    use_llm_vision: bool = True
    probe_rtsp_if_stopped: bool = False


class AutoProvisionRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    rtsp_url: str = Field(default="", max_length=500)
    building: str = Field(default="", max_length=80)
    floor: str = Field(default="", max_length=40)
    location: str = Field(default="", max_length=200)
    camera_ip: str = Field(default="", max_length=80)
    camera_vendor: str = Field(default="", max_length=64)
    assignee_name: str = Field(default="", max_length=80)
    assignee_phone: str = Field(default="", max_length=40)
    assignee_id: str = Field(default="", max_length=80)
    auto_roi: bool = True
    start_monitor: bool = True
    door_block_time: Optional[int] = Field(default=None, ge=10, le=300)
    suspect_threshold: Optional[int] = Field(default=None, ge=15, le=300)
    update_if_exists: bool = True


class McpConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    auth_mode: Optional[str] = Field(default=None, pattern="^(mcp_token|operator_token)$")
    mcp_token: Optional[str] = Field(default=None, max_length=256)
    allow_write_tools: Optional[bool] = None
    enabled_tools: Optional[list[str]] = None
    max_requests_per_minute: Optional[int] = Field(default=None, ge=5, le=600)
    public_endpoint_base_url: Optional[str] = Field(default=None, max_length=300)


# ---------- Shared Domain Adapters ----------
def _serialize_elevator_safe(elevator_service, elevator) -> dict[str, Any]:
    raw = elevator.to_dict() if hasattr(elevator, "to_dict") else {}
    cfg = raw.get("config") if isinstance(raw.get("config"), dict) else {}
    cal = raw.get("last_calibration") if isinstance(raw.get("last_calibration"), dict) else {}
    rois = raw.get("rois") if isinstance(raw.get("rois"), list) else []
    elevator_id = str(raw.get("id") or getattr(elevator, "id", ""))
    running = False
    monitor_status = {}
    if elevator_service:
        try:
            running = bool(elevator_service.is_monitor_running(elevator_id))
        except Exception:
            running = False
        try:
            monitor_status = elevator_service.get_cached_monitor_status(elevator_id) or {}
        except Exception:
            monitor_status = {}

    return {
        "id": elevator_id,
        "name": raw.get("name", ""),
        "building": raw.get("building", ""),
        "floor": raw.get("floor", ""),
        "location": raw.get("location", ""),
        "state": raw.get("state", ""),
        "is_active": bool(raw.get("is_active", True)),
        "monitor_running": running,
        "camera_ip": raw.get("camera_ip", ""),
        "rtsp_url": redact_stream_url(raw.get("rtsp_url", "")),
        "assignee_id": raw.get("assignee_id", ""),
        "roi_count": len(rois),
        "rois": rois,
        "config": {
            "door_block_time": cfg.get("door_block_time"),
            "suspect_threshold": cfg.get("suspect_threshold"),
            "door_baseline_status": cal.get("door_baseline_status") or ("uncalibrated" if not cal else "verified"),
            "door_baseline_required": bool(cal.get("door_baseline_required", False)),
        },
        "monitor_status": monitor_status,
    }


def _serialize_alarm_safe(alarm) -> dict[str, Any]:
    data = alarm.to_dict() if hasattr(alarm, "to_dict") else {}
    return {
        "id": data.get("id", ""),
        "elevator_id": data.get("elevator_id", ""),
        "elevator_name": data.get("elevator_name", ""),
        "alarm_type": data.get("alarm_type", ""),
        "level": data.get("level", ""),
        "status": data.get("status", ""),
        "occurred_at": data.get("occurred_at"),
        "resolved_at": data.get("resolved_at"),
        "duration_seconds": data.get("duration_seconds", 0),
        "description": data.get("description", ""),
        "location": data.get("location", ""),
        "handler": data.get("handler", ""),
        "handle_note": data.get("handle_note", ""),
        "has_snapshots": bool(data.get("images")),
        "snapshot_count": len(data.get("images") or []),
    }


def _build_system_overview_payload(target: Any) -> dict[str, Any]:
    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    work_order_service = getattr(elevator_service, "work_order_service", None) if elevator_service else None

    elevators = elevator_service.get_all_elevators() if elevator_service else []
    running_count = (
        sum(1 for e in elevators if elevator_service.is_monitor_running(e.id))
        if elevator_service
        else 0
    )
    active_alarms = alarm_service.get_active_alarms() if alarm_service else []
    pending_alarms = alarm_service.get_pending_alarms() if alarm_service else []
    alarm_stats = alarm_service.get_stats(days=30) if alarm_service else {}

    open_orders = []
    overdue_count = 0
    if work_order_service:
        orders = work_order_service.get_work_orders(status="open", limit=100)
        for wo in orders:
            serialized = work_order_service.serialize_work_order(wo)
            open_orders.append(serialized)
            if serialized.get("is_overdue"):
                overdue_count += 1

    storage_status = _storage_svc(target).get_status()
    return {
        "elevators": {
            "total": len(elevators),
            "monitor_running": running_count,
            "by_state": {
                s: sum(1 for e in elevators if getattr(getattr(e, "state", None), "value", e.state) == s)
                for s in sorted({getattr(getattr(e, "state", None), "value", str(e.state)) for e in elevators})
            },
        },
        "alarms": {
            "active_count": len(active_alarms),
            "pending_count": len(pending_alarms),
            "stats_30d": alarm_stats,
        },
        "work_orders": {
            "open_count": len(open_orders),
            "overdue_count": overdue_count,
        },
        "storage": {
            "disk_health": storage_status.get("disk_health"),
            "disk_used_percent": (storage_status.get("disk") or {}).get("used_percent"),
        },
    }


def _build_live_ops_snapshot(target: Any) -> dict[str, Any]:
    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    overview = _build_system_overview_payload(target)

    elevators = elevator_service.get_all_elevators() if elevator_service else []
    recent_alarms = alarm_service.get_alarms(limit=10) if alarm_service else []

    return {
        "overview": overview,
        "elevators_sample": [_serialize_elevator_safe(elevator_service, e) for e in elevators[:15]],
        "recent_alarms": [_serialize_alarm_safe(a) for a in recent_alarms],
    }


def _resolve_alarm_snapshot_path(target: Any, alarm, *, include_snapshot: bool) -> Path | None:
    if not include_snapshot or not getattr(alarm, "images", None):
        return None
    runtime = get_runtime_optional(target)
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    if alarm_service and getattr(alarm_service, "db", None) is not None:
        resolved = _resolve_alarm_image_path(alarm_service, alarm.images[0])
        if resolved and resolved.is_file():
            return resolved
    # Fallback relative to runtime root when mocked service lacks .db
    raw_ref = str(alarm.images[0] or "").strip()
    if not raw_ref or "://" in raw_ref or Path(raw_ref).is_absolute():
        return None
    candidate = (_runtime_root_from_target(target) / raw_ref).resolve(strict=False)
    return candidate if candidate.is_file() else None


def _check_mobile_case_lock(target: Any, alarm_id: str) -> str | None:
    runtime = get_runtime_optional(target)
    store = getattr(getattr(runtime, "db_service", None), "project_access", None)
    if not store or not store.isolation_enabled():
        return None
    with store.db._get_connection() as conn:
        case = conn.execute(
            "SELECT 1 FROM access_cases WHERE alarm_id=? AND state!='waiting'",
            (alarm_id,),
        ).fetchone()
    if case:
        return "alarm_locked_by_mobile_case_workflow"
    return None


def _execute_mcp_tool(target: Any, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    work_order_service = getattr(elevator_service, "work_order_service", None) if elevator_service else None
    system_config = getattr(runtime, "system_config", None) if runtime else None

    if tool_name == "get_system_overview":
        return _build_system_overview_payload(target)

    if tool_name == "list_elevators":
        elevators = elevator_service.get_all_elevators() if elevator_service else []
        project_filter = str(arguments.get("project") or "").strip().lower()
        status_filter = str(arguments.get("status") or "").strip().lower()
        keyword = str(arguments.get("keyword") or "").strip().lower()

        items = []
        for elev in elevators:
            serialized = _serialize_elevator_safe(elevator_service, elev)
            if project_filter and project_filter != str(serialized.get("building") or "").strip().lower():
                continue
            if status_filter and status_filter != str(serialized.get("state") or "").strip().lower():
                continue
            if keyword:
                haystack = f"{serialized['id']} {serialized['name']} {serialized['building']} {serialized['location']}".lower()
                if keyword not in haystack:
                    continue
            items.append(serialized)
        return {"count": len(items), "elevators": items}

    if tool_name == "get_elevator_detail":
        elevator_id = str(arguments.get("elevator_id") or "").strip()
        if not elevator_id:
            raise ValueError("elevator_id_required")
        elev = elevator_service.get_elevator(elevator_id) if elevator_service else None
        if elev is None:
            raise ValueError(f"elevator_not_found: {elevator_id}")
        detail = _serialize_elevator_safe(elevator_service, elev)
        try:
            detail["diagnostics"] = elevator_service.get_monitor_diagnostics(elevator_id)
        except Exception:
            detail["diagnostics"] = {}
        return detail

    if tool_name == "list_alarms":
        if not alarm_service:
            return {"count": 0, "alarms": [], "stats": {}}
        status_val = str(arguments.get("status") or "").strip().lower()
        type_val = str(arguments.get("alarm_type") or "").strip().lower()
        elevator_id = str(arguments.get("elevator_id") or "").strip() or None
        days = max(1, min(365, int(arguments.get("days") or 30)))
        limit = max(1, min(100, int(arguments.get("limit") or 20)))

        parsed_status = AlarmStatus(status_val) if status_val else None
        parsed_type = AlarmType(type_val) if type_val else None
        alarms = alarm_service.get_alarms(
            elevator_id=elevator_id,
            status=parsed_status,
            alarm_type=parsed_type,
            limit=limit,
        )
        return {
            "count": len(alarms),
            "alarms": [_serialize_alarm_safe(a) for a in alarms],
            "stats": alarm_service.get_stats(days=days),
        }

    if tool_name == "list_work_orders":
        if not work_order_service:
            return {"count": 0, "work_orders": []}
        status_val = str(arguments.get("status") or "").strip() or None
        elevator_id = str(arguments.get("elevator_id") or "").strip() or None
        overdue_only = bool(arguments.get("overdue_only", False))
        limit = max(1, min(100, int(arguments.get("limit") or 20)))
        orders = work_order_service.get_work_orders(
            limit=limit,
            elevator_id=elevator_id,
            status=status_val,
        )
        serialized = [work_order_service.serialize_work_order(wo) for wo in orders]
        if overdue_only:
            serialized = [item for item in serialized if item.get("is_overdue")]
        return {"count": len(serialized), "work_orders": serialized}

    if tool_name == "get_storage_and_ops_status":
        fleet_svc = _fleet_svc(target)
        license_svc = _license_svc(target)
        return {
            "storage": _storage_svc(target).get_status(),
            "fleet": fleet_svc.get_fleet_overview() if fleet_svc else {},
            "license": license_svc.get_status() if license_svc else {},
        }

    if tool_name == "list_audit_events":
        action = str(arguments.get("action") or "").strip()
        query = str(arguments.get("query") or "").strip()
        limit = max(1, min(200, int(arguments.get("limit") or 30)))
        events = read_audit_events(system_config, limit=limit, action=action, query=query)
        return {"count": len(events), "events": events}

    if tool_name == "ai_analyze_alarm":
        alarm_id = str(arguments.get("alarm_id") or "").strip()
        if not alarm_id:
            raise ValueError("alarm_id_required")
        alarm = alarm_service.get_alarm(alarm_id) if alarm_service else None
        if alarm is None:
            raise ValueError(f"alarm_not_found: {alarm_id}")
        include_snapshot = bool(arguments.get("include_snapshot", True))
        snapshot_path = _resolve_alarm_snapshot_path(target, alarm, include_snapshot=include_snapshot)
        result = _llm_svc(target).analyze_alarm_snapshot(
            _serialize_alarm_safe(alarm),
            image_path=snapshot_path,
        )
        if not result.get("ok"):
            raise ValueError(result.get("message") or result.get("error_code") or "ai_analysis_failed")
        return result

    if tool_name == "start_or_stop_monitor":
        elevator_id = str(arguments.get("elevator_id") or "").strip()
        action = str(arguments.get("action") or "").strip().lower()
        if not elevator_id or action not in {"start", "stop"}:
            raise ValueError("invalid_monitor_arguments")
        if not elevator_service or not elevator_service.get_elevator(elevator_id):
            raise ValueError(f"elevator_not_found: {elevator_id}")
        ok = (
            elevator_service.start_monitor(elevator_id)
            if action == "start"
            else elevator_service.stop_monitor(elevator_id)
        )
        return {"ok": bool(ok), "elevator_id": elevator_id, "action": action}

    if tool_name == "handle_alarm":
        alarm_id = str(arguments.get("alarm_id") or "").strip()
        action = str(arguments.get("action") or "").strip().lower()
        if not alarm_id or action not in {"start_handle", "resolve"}:
            raise ValueError("invalid_handle_alarm_arguments")
        lock_error = _check_mobile_case_lock(target, alarm_id)
        if lock_error:
            raise ValueError(lock_error)
        if not alarm_service or not alarm_service.get_alarm(alarm_id):
            raise ValueError(f"alarm_not_found: {alarm_id}")
        handler = str(arguments.get("handler") or "MCP").strip()
        note = str(arguments.get("note") or "").strip()
        ok = (
            alarm_service.start_handle(alarm_id, handler=handler, note=note)
            if action == "start_handle"
            else alarm_service.resolve_alarm(alarm_id, handler=handler, note=note)
        )
        return {"ok": bool(ok), "alarm_id": alarm_id, "action": action}

    if tool_name == "add_work_order_note":
        work_order_id = str(arguments.get("work_order_id") or "").strip()
        note = str(arguments.get("note") or "").strip()
        operator_name = str(arguments.get("operator_name") or "MCP").strip()
        if not work_order_service:
            raise ValueError("work_order_service_unavailable")
        wo = work_order_service.add_note(
            work_order_id,
            note=note,
            operator_name=operator_name,
        )
        return {"ok": True, "work_order": work_order_service.serialize_work_order(wo)}

    if tool_name == "get_elevator_snapshot":
        elevator_id = str(arguments.get("elevator_id") or "").strip()
        if not elevator_id:
            raise ValueError("elevator_id_required")
        return capture_elevator_snapshot_payload(
            target,
            elevator_id,
            probe_rtsp_if_stopped=bool(arguments.get("probe_rtsp_if_stopped", False)),
            draw_current_rois=bool(arguments.get("draw_current_rois", False)),
            max_width=int(arguments.get("max_width") or 960),
        )

    if tool_name in {
        "discover_lan_cameras",
        "list_assignees",
        "create_assignee",
        "create_elevator",
        "confirm_door_baseline",
        "update_system_settings",
    }:
        return _execute_agent_tool(
            target,
            tool_name,
            arguments,
            allow_mutations=True,
            llm_service=_llm_svc(target),
            request=target,
        )

    if tool_name == "update_elevator_rois_and_config":
        return _execute_agent_tool(
            target,
            "update_elevator_config",
            arguments,
            allow_mutations=True,
            llm_service=_llm_svc(target),
            request=target,
        )

    if tool_name == "auto_draw_elevator_rois":
        elevator_id = str(arguments.get("elevator_id") or "").strip()
        if not elevator_id:
            raise ValueError("elevator_id_required")
        return auto_draw_elevator_rois(
            target,
            elevator_id,
            apply=bool(arguments.get("apply", True)),
            use_llm_vision=bool(arguments.get("use_llm_vision", True)),
            probe_rtsp_if_stopped=bool(arguments.get("probe_rtsp_if_stopped", False)),
            llm_service=_llm_svc(target),
        )

    if tool_name == "auto_provision_elevator":
        return auto_provision_elevator(
            target,
            name=str(arguments.get("name") or ""),
            rtsp_url=str(arguments.get("rtsp_url") or ""),
            building=str(arguments.get("building") or ""),
            floor=str(arguments.get("floor") or ""),
            location=str(arguments.get("location") or ""),
            camera_ip=str(arguments.get("camera_ip") or ""),
            camera_vendor=str(arguments.get("camera_vendor") or ""),
            assignee_name=str(arguments.get("assignee_name") or ""),
            assignee_phone=str(arguments.get("assignee_phone") or ""),
            assignee_id=str(arguments.get("assignee_id") or ""),
            auto_roi=bool(arguments.get("auto_roi", True)),
            start_monitor=bool(arguments.get("start_monitor", True)),
            door_block_time=arguments.get("door_block_time"),
            suspect_threshold=arguments.get("suspect_threshold"),
            update_if_exists=bool(arguments.get("update_if_exists", True)),
            llm_service=_llm_svc(target),
        )

    raise ValueError(f"unknown_tool: {tool_name}")


def _read_mcp_resource(target: Any, uri: str) -> dict[str, Any]:
    if uri == "elevator://system/overview":
        return _execute_mcp_tool(target, "get_system_overview", {})
    if uri == "elevator://elevators/list":
        return _execute_mcp_tool(target, "list_elevators", {})
    if uri == "elevator://alarms/recent":
        return _execute_mcp_tool(target, "list_alarms", {"limit": 30})
    if uri == "elevator://storage/status":
        return _execute_mcp_tool(target, "get_storage_and_ops_status", {})
    raise ValueError(f"unknown_resource: {uri}")


def _build_client_snippets(request: Request, mcp_cfg: dict[str, Any]) -> dict[str, str]:
    custom_base = str(mcp_cfg.get("public_endpoint_base_url") or "").strip().rstrip("/")
    if not custom_base:
        base_url = str(request.base_url).rstrip("/")
    else:
        base_url = custom_base
    endpoint_url = f"{base_url}/api/mcp"
    auth_mode = str(mcp_cfg.get("auth_mode") or "mcp_token")

    if auth_mode == "operator_token":
        headers = {"X-Operator-Token": "<你的管理员操作令牌>"}
    else:
        headers = {"Authorization": "Bearer <你的MCP访问令牌(通过生成/轮换按钮获取)>"}

    antigravity_cursor = {
        "mcpServers": {
            "elevator-monitor": {
                "url": endpoint_url,
                "headers": headers,
            }
        }
    }
    claude_desktop = {
        "mcpServers": {
            "elevator-monitor": {
                "type": "http",
                "url": endpoint_url,
                "headers": headers,
            }
        }
    }
    return {
        "endpoint_url": endpoint_url,
        "antigravity_or_cursor": json.dumps(antigravity_cursor, ensure_ascii=False, indent=2),
        "claude_desktop": json.dumps(claude_desktop, ensure_ascii=False, indent=2),
    }


def _extract_bearer_or_mcp_token(request: Request) -> str:
    explicit = request.headers.get("x-mcp-token", "").strip()
    if explicit:
        return explicit
    auth_header = request.headers.get("authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


def _authenticate_mcp_request(request: Request, mcp_cfg: dict[str, Any]) -> tuple[bool, str]:
    auth_mode = str(mcp_cfg.get("auth_mode") or "mcp_token")
    allow_write = bool(mcp_cfg.get("allow_write_tools"))

    if auth_mode == "mcp_token":
        expected = str(mcp_cfg.get("mcp_token") or "")
        if not expected:
            raise HTTPException(status_code=503, detail="mcp_token_not_configured")
        supplied = _extract_bearer_or_mcp_token(request)
        if not supplied or not hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8")):
            raise HTTPException(status_code=401, detail="invalid_mcp_token")
        return allow_write, "mcp_token"

    # operator_token mode: verify operator token or RBAC admin session
    admin_session = get_active_admin_session(request)
    if admin_session is not None:
        can_write = allow_write and bool(admin_session.get("permissions", {}).get("write"))
        return can_write, f"rbac:{admin_session.get('username', 'admin')}"

    runtime = get_runtime_optional(request)
    sys_cfg = get_auth_config(request)
    store = getattr(getattr(runtime, "db_service", None), "project_access", None)
    isolation_active = bool(store and store.isolation_enabled())
    auth_active = is_auth_enabled(sys_cfg) or isolation_active

    op_token = request.headers.get("x-operator-token", "").strip()
    expected_op = str(getattr(sys_cfg, "operator_token", "") or "")
    if auth_active:
        if not expected_op:
            raise HTTPException(status_code=503, detail="operator_token_not_configured")
        if not is_operator_token_valid(sys_cfg, op_token):
            raise HTTPException(status_code=401, detail="invalid_operator_token")
    return allow_write, "operator_token"


# ---------- Admin LLM Endpoints ----------
@router.get("/api/ai/llm/config", dependencies=[Depends(require_write_access)])
async def get_ai_llm_config(request: Request):
    svc = _llm_svc(request)
    return {
        "config": svc.get_config(decrypt_secrets=False),
        "presets": svc.get_presets(),
    }


@router.put("/api/ai/llm/config", dependencies=[Depends(require_write_access)])
async def update_ai_llm_config(body: AiLlmConfigPatch, request: Request):
    svc = _llm_svc(request)
    updates = body.model_dump(exclude_none=True)
    try:
        updated = svc.update_config(updates)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    runtime = get_runtime_optional(request)
    append_audit_event(
        getattr(runtime, "system_config", None),
        request=request,
        action="ai_llm.config_update",
        resource_type="ai_llm",
        resource_id="default",
        resource_name=updated.get("provider") or "ai_llm",
        details={
            "enabled": updated.get("enabled"),
            "provider": updated.get("provider"),
            "model": updated.get("model"),
            "api_key_configured": updated.get("api_key_configured"),
        },
    )
    return {
        "config": updated,
        "presets": svc.get_presets(),
    }


@router.post("/api/ai/llm/test", dependencies=[Depends(require_write_access)])
async def test_ai_llm_connection(request: Request, body: AiLlmTestRequest | None = None):
    svc = _llm_svc(request)
    override = body.model_dump(exclude_none=True) if body is not None else None
    if override == {"clear_api_key": False}:
        override = None
    result = await run_in_threadpool(svc.test_connection, override)
    return {
        **result,
        "config": svc.get_config(decrypt_secrets=False),
    }


@router.post("/api/ai/assistant/chat", dependencies=[Depends(require_write_access)])
async def chat_with_ops_assistant(body: AssistantChatRequest, request: Request):
    svc = _llm_svc(request)
    snapshot = await run_in_threadpool(_build_live_ops_snapshot, request) if body.include_live_context else None
    history = [item.model_dump() for item in body.history]
    result = await run_in_threadpool(
        svc.ask_ops_assistant,
        body.question,
        context_snapshot=snapshot,
        history=history,
    )
    if not result.get("ok"):
        status_code = 400 if result.get("error_code") in {"llm_disabled", "base_url_required", "model_required"} else 502
        raise HTTPException(status_code=status_code, detail=result.get("message") or result.get("error_code"))
    return result


@router.post("/api/ai/agent/execute", dependencies=[Depends(require_write_access)])
async def execute_ai_config_agent(body: AgentExecuteRequest, request: Request):
    llm_svc = _llm_svc(request)
    history = [item.model_dump() for item in body.history]
    result = await run_in_threadpool(
        run_config_agent,
        request,
        instruction=body.instruction,
        llm_service=llm_svc,
        mode=body.mode,
        history=history,
        request=request,
    )
    if not result.get("ok"):
        status_code = 400 if result.get("error_code") in {"llm_disabled", "base_url_required", "model_required"} else 502
        raise HTTPException(status_code=status_code, detail=result.get("message") or result.get("error_code"))

    runtime = get_runtime_optional(request)
    append_audit_event(
        getattr(runtime, "system_config", None),
        request=request,
        action="ai_agent.execute",
        resource_type="ai_agent",
        resource_id=body.mode,
        resource_name=result.get("model") or "ai_agent",
        details={
            "mode": body.mode,
            "steps_executed": result.get("steps_executed"),
            "tools": [item.get("tool") for item in (result.get("actions_taken") or [])],
        },
    )
    return result


@router.post("/api/ai/elevators/{elevator_id}/auto-roi", dependencies=[Depends(require_write_access)])
async def ai_auto_draw_elevator_rois(
    elevator_id: str,
    request: Request,
    body: AutoRoiRequest | None = None,
):
    opts = body or AutoRoiRequest()
    try:
        result = await run_in_threadpool(
            auto_draw_elevator_rois,
            request,
            elevator_id,
            apply=opts.apply,
            use_llm_vision=opts.use_llm_vision,
            probe_rtsp_if_stopped=opts.probe_rtsp_if_stopped,
            llm_service=_llm_svc(request),
        )
    except ValueError as exc:
        msg = str(exc)
        status_code = 404 if "not_found" in msg else 400
        raise HTTPException(status_code=status_code, detail=msg) from exc

    runtime = get_runtime_optional(request)
    append_audit_event(
        getattr(runtime, "system_config", None),
        request=request,
        action="ai_agent.auto_roi",
        resource_type="elevator",
        resource_id=elevator_id,
        resource_name=result.get("elevator_name") or elevator_id,
        details={"source": result.get("source"), "roi_count": len(result.get("rois") or []), "applied": opts.apply},
    )
    return result


@router.post("/api/ai/auto-provision", dependencies=[Depends(require_write_access)])
async def ai_auto_provision_elevator(body: AutoProvisionRequest, request: Request):
    try:
        result = await run_in_threadpool(
            auto_provision_elevator,
            request,
            name=body.name,
            rtsp_url=body.rtsp_url,
            building=body.building,
            floor=body.floor,
            location=body.location,
            camera_ip=body.camera_ip,
            camera_vendor=body.camera_vendor,
            assignee_name=body.assignee_name,
            assignee_phone=body.assignee_phone,
            assignee_id=body.assignee_id,
            auto_roi=body.auto_roi,
            start_monitor=body.start_monitor,
            door_block_time=body.door_block_time,
            suspect_threshold=body.suspect_threshold,
            update_if_exists=body.update_if_exists,
            llm_service=_llm_svc(request),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    runtime = get_runtime_optional(request)
    append_audit_event(
        getattr(runtime, "system_config", None),
        request=request,
        action="ai_agent.auto_provision",
        resource_type="elevator",
        resource_id=result.get("elevator_id") or "",
        resource_name=result.get("elevator_name") or body.name,
        details={"roi_source": result.get("roi_source"), "monitor_running": result.get("monitor_running")},
    )
    return result


@router.post("/api/ai/alarms/{alarm_id}/analyze", dependencies=[Depends(require_write_access)])
async def analyze_alarm_with_ai(
    alarm_id: str,
    request: Request,
    body: AnalyzeAlarmRequest | None = None,
):
    runtime = get_runtime_optional(request)
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    alarm = alarm_service.get_alarm(alarm_id) if alarm_service else None
    if alarm is None:
        raise HTTPException(status_code=404, detail="alarm_not_found")

    include_snapshot = body.include_snapshot if body is not None else True
    snapshot_path = _resolve_alarm_snapshot_path(request, alarm, include_snapshot=include_snapshot)
    result = await run_in_threadpool(
        _llm_svc(request).analyze_alarm_snapshot,
        _serialize_alarm_safe(alarm),
        image_path=snapshot_path,
    )
    if not result.get("ok"):
        status_code = 400 if result.get("error_code") in {"llm_disabled", "base_url_required", "model_required"} else 502
        raise HTTPException(status_code=status_code, detail=result.get("message") or result.get("error_code"))
    return result


# ---------- Admin MCP Management Endpoints ----------
@router.get("/api/mcp/config", dependencies=[Depends(require_write_access)])
async def get_mcp_server_config(request: Request):
    svc = _mcp_svc(request)
    cfg = svc.get_config(decrypt_secrets=False)
    return {
        "config": cfg,
        "endpoint_path": "/api/mcp",
        "supported_protocols": list(MCP_SUPPORTED_PROTOCOLS),
        "tools": svc.get_tool_catalog(),
        "resources": MCP_RESOURCE_CATALOG,
        "recent_calls": svc.get_recent_calls(limit=30),
        "client_snippets": _build_client_snippets(request, cfg),
    }


@router.put("/api/mcp/config", dependencies=[Depends(require_write_access)])
async def update_mcp_server_config(body: McpConfigPatch, request: Request):
    svc = _mcp_svc(request)
    try:
        updated = svc.update_config(body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    runtime = get_runtime_optional(request)
    append_audit_event(
        getattr(runtime, "system_config", None),
        request=request,
        action="mcp.config_update",
        resource_type="mcp_server",
        resource_id="default",
        resource_name="mcp_server",
        details={
            "enabled": updated.get("enabled"),
            "auth_mode": updated.get("auth_mode"),
            "allow_write_tools": updated.get("allow_write_tools"),
            "enabled_tools": updated.get("enabled_tools"),
        },
    )
    return {
        "config": updated,
        "endpoint_path": "/api/mcp",
        "supported_protocols": list(MCP_SUPPORTED_PROTOCOLS),
        "tools": svc.get_tool_catalog(),
        "resources": MCP_RESOURCE_CATALOG,
        "recent_calls": svc.get_recent_calls(limit=30),
        "client_snippets": _build_client_snippets(request, updated),
    }


@router.post("/api/mcp/token/rotate", dependencies=[Depends(require_write_access)])
async def rotate_mcp_access_token(request: Request):
    svc = _mcp_svc(request)
    rotated = svc.rotate_token()
    cfg = rotated["config"]

    runtime = get_runtime_optional(request)
    append_audit_event(
        getattr(runtime, "system_config", None),
        request=request,
        action="mcp.token_rotate",
        resource_type="mcp_server",
        resource_id="default",
        resource_name="mcp_token",
        details={"auth_mode": cfg.get("auth_mode")},
    )
    return {
        "token": rotated["token"],
        "config": cfg,
        "client_snippets": _build_client_snippets(request, cfg),
    }


@router.post("/api/mcp/self-test", dependencies=[Depends(require_write_access)])
async def run_mcp_self_test(request: Request):
    svc = _mcp_svc(request)
    cfg = svc.get_config(decrypt_secrets=False)
    started = time.perf_counter()

    def _run():
        init_res = svc.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "self-test", "version": "1.0"}},
            },
            tool_executor=lambda name, args: _execute_mcp_tool(request, name, args),
            resource_reader=lambda uri: _read_mcp_resource(request, uri),
            client_ip="127.0.0.1",
            can_write=bool(cfg.get("allow_write_tools")),
        )
        tools_res = svc.handle_jsonrpc(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            tool_executor=lambda name, args: _execute_mcp_tool(request, name, args),
            resource_reader=lambda uri: _read_mcp_resource(request, uri),
            client_ip="127.0.0.1",
            can_write=bool(cfg.get("allow_write_tools")),
        )
        call_res = svc.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "get_system_overview", "arguments": {}},
            },
            tool_executor=lambda name, args: _execute_mcp_tool(request, name, args),
            resource_reader=lambda uri: _read_mcp_resource(request, uri),
            client_ip="127.0.0.1",
            can_write=bool(cfg.get("allow_write_tools")),
        )
        return init_res, tools_res, call_res

    init_res, tools_res, call_res = await run_in_threadpool(_run)
    latency_ms = int((time.perf_counter() - started) * 1000)
    protocol_version = ((init_res or {}).get("result") or {}).get("protocolVersion", "")
    tools_list = ((tools_res or {}).get("result") or {}).get("tools") or []
    call_ok = bool(call_res and not (call_res.get("result") or {}).get("isError") and not call_res.get("error"))
    return {
        "ok": bool(protocol_version and call_ok),
        "enabled": bool(cfg.get("enabled")),
        "protocol_version": protocol_version,
        "tool_count": len(tools_list),
        "overview_ok": call_ok,
        "latency_ms": latency_ms,
        "recent_calls": svc.get_recent_calls(limit=10),
    }


# ---------- Streamable HTTP MCP Endpoint (/api/mcp) ----------
@router.post("/api/mcp")
async def mcp_streamable_http_endpoint(request: Request):
    svc = _mcp_svc(request)
    mcp_cfg = svc.get_config(decrypt_secrets=True)
    if not bool(mcp_cfg.get("enabled")):
        raise HTTPException(status_code=503, detail="mcp_server_disabled")

    can_write, auth_principal = _authenticate_mcp_request(request, mcp_cfg)
    client_ip = request.client.host if request.client else "unknown"
    if not svc.check_rate_limit(f"{auth_principal}:{client_ip}"):
        raise HTTPException(status_code=429, detail="mcp_rate_limit_exceeded")

    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error: invalid JSON payload"},
            },
            status_code=400,
        )

    def _dispatch():
        return svc.handle_jsonrpc(
            payload,
            tool_executor=lambda name, args: _execute_mcp_tool(request, name, args),
            resource_reader=lambda uri: _read_mcp_resource(request, uri),
            client_ip=client_ip,
            can_write=can_write,
        )

    rpc_response = await run_in_threadpool(_dispatch)

    if isinstance(payload, dict) and payload.get("method") == "tools/call":
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        tool_name = str(params.get("name") or "")
        runtime = get_runtime_optional(request)
        ok_result = bool(
            rpc_response
            and "error" not in rpc_response
            and not (rpc_response.get("result") or {}).get("isError")
        )
        append_audit_event(
            getattr(runtime, "system_config", None),
            request=request,
            action="mcp.tool_call",
            result="success" if ok_result else "failed",
            resource_type="mcp_tool",
            resource_id=tool_name or "unknown",
            resource_name=tool_name,
            details={"client_ip": client_ip, "auth_principal": auth_principal},
        )

    if rpc_response is None:
        return Response(status_code=202)

    session_id = request.headers.get("mcp-session-id", "").strip() or f"mcp-{secrets.token_hex(12)}"
    return JSONResponse(
        rpc_response,
        headers={
            "Mcp-Session-Id": session_id,
            "Cache-Control": "no-store",
        },
    )


@router.get("/api/mcp")
async def mcp_streamable_http_get():
    return Response(status_code=405, headers={"Allow": "POST, DELETE"})


@router.delete("/api/mcp")
async def mcp_streamable_http_delete():
    return Response(status_code=204)
