"""Unified Phase 1 + Phase 2 Commercial Operations API (/api/commercial/*)."""

from __future__ import annotations

from dataclasses import asdict
import hmac
import threading
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..core.ebike_detector import EBikeService
from ..core.onnx_runtime_backend import detect_accelerator_capabilities
from ..services.admin_rbac_service import AdminRbacService, RateLimitError
from ..services.auth_service import (
    _extract_admin_session_token,
    get_or_create_admin_rbac_service,
    require_super_admin_access,
    require_write_access,
)
from ..services.camera_discovery_service import build_rtsp_templates, discover_lan_cameras
from ..services.escalation_channel_service import EscalationChannelService
from ..services.fleet_ops_service import FleetOpsService
from ..services.host_watchdog_service import HostWatchdogService
from ..services.license_service import LicenseService
from ..services.model_hot_update_service import MAX_MODEL_UPLOAD_BYTES, ModelHotUpdateService
from ..services.storage_maintenance_service import StorageMaintenanceService


router = APIRouter(prefix="/api/commercial", tags=["商用运维与授权"])
_service_init_lock = threading.Lock()


def _get_service(request: Request, attr: str, factory):
    state = getattr(request.app, "state", None)
    svc = getattr(state, attr, None) if state is not None else None
    if svc is not None:
        return svc
    with _service_init_lock:
        svc = getattr(state, attr, None) if state is not None else None
        if svc is not None:
            return svc
        svc = factory(request)
        if state is not None:
            setattr(state, attr, svc)
        return svc


def _runtime_root_from_request(request: Request):
    runtime = getattr(getattr(request.app, "state", None), "runtime", None)
    if runtime and getattr(runtime, "runtime_root", None):
        return runtime.runtime_root
    from pathlib import Path

    return Path(__file__).resolve().parents[2]


def _db_path_from_request(request: Request) -> str:
    runtime = getattr(getattr(request.app, "state", None), "runtime", None)
    if runtime and getattr(runtime, "db_service", None) and getattr(runtime.db_service, "db_path", None):
        return str(runtime.db_service.db_path)
    return str(_runtime_root_from_request(request) / "data" / "elevator.db")


def _config_path_from_request(request: Request):
    runtime = getattr(getattr(request.app, "state", None), "runtime", None)
    if runtime and getattr(runtime, "config_path", None):
        return runtime.config_path
    return _runtime_root_from_request(request) / "config" / "system.json"


def _storage_svc(request: Request) -> StorageMaintenanceService:
    return _get_service(
        request,
        "storage_maintenance_service",
        lambda req: StorageMaintenanceService(
            _runtime_root_from_request(req),
            db_path=_db_path_from_request(req),
            config_path=_config_path_from_request(req),
        ),
    )


def _rbac_svc(request: Request) -> AdminRbacService:
    svc = get_or_create_admin_rbac_service(request)
    if svc is not None:
        return svc
    return _get_service(
        request,
        "admin_rbac_service",
        lambda req: AdminRbacService(_db_path_from_request(req)),
    )


def _ebike_svc(request: Request) -> EBikeService:
    return _get_service(
        request,
        "ebike_service",
        lambda req: EBikeService(_runtime_root_from_request(req)),
    )


def _escalation_svc(request: Request) -> EscalationChannelService:
    return _get_service(
        request,
        "escalation_channel_service",
        lambda req: EscalationChannelService(
            _runtime_root_from_request(req),
            vault=getattr(getattr(req.app, "state", None), "secret_vault", None),
        ),
    )


def _license_svc(request: Request) -> LicenseService:
    return _get_service(
        request,
        "license_service",
        lambda req: LicenseService(_runtime_root_from_request(req)),
    )


def _watchdog_svc(request: Request) -> HostWatchdogService:
    return _get_service(
        request,
        "host_watchdog_service",
        lambda req: HostWatchdogService(
            _runtime_root_from_request(req),
            vault=getattr(getattr(req.app, "state", None), "secret_vault", None),
        ),
    )


def _fleet_svc(request: Request) -> FleetOpsService:
    return _get_service(
        request,
        "fleet_ops_service",
        lambda req: FleetOpsService(_runtime_root_from_request(req)),
    )


def _model_update_svc(request: Request) -> ModelHotUpdateService:
    return _get_service(
        request,
        "model_hot_update_service",
        lambda req: ModelHotUpdateService(
            _runtime_root_from_request(req),
            resource_root=getattr(getattr(getattr(req.app, "state", None), "runtime", None), "resource_root", None),
        ),
    )


def _active_monitor_count(request: Request) -> int:
    runtime = getattr(getattr(request.app, "state", None), "runtime", None)
    es = getattr(runtime, "elevator_service", None) if runtime else None
    if not es:
        return 0
    try:
        return sum(1 for e in es.get_all_elevators() if es.is_monitor_running(e.id))
    except Exception:
        return 0


# ---------- Models ----------
class StoragePolicyPatch(BaseModel):
    auto_cleanup_enabled: Optional[bool] = None
    evidence_retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    log_retention_days: Optional[int] = Field(default=None, ge=1, le=365)
    backup_retention_count: Optional[int] = Field(default=None, ge=1, le=200)
    disk_warning_percent: Optional[float] = Field(default=None, ge=50.0, le=95.0)
    disk_critical_percent: Optional[float] = Field(default=None, ge=55.0, le=98.0)
    scheduled_backup_enabled: Optional[bool] = None
    backup_interval_hours: Optional[int] = Field(default=None, ge=1, le=720)


class CleanupRunRequest(BaseModel):
    force_critical: bool = False


class CreateRbacAccountRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    display_name: str = Field(default="", max_length=80)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="operator")


class UpdateRbacAccountRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=80)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    new_password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class RbacLoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class EBikeConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    confidence_threshold: Optional[float] = Field(default=None, ge=0.15, le=0.95)
    class_ids: Optional[list[int]] = None
    min_confirm_frames: Optional[int] = Field(default=None, ge=1, le=20)
    confirm_window_seconds: Optional[float] = Field(default=None, ge=0.5, le=30.0)
    cooldown_seconds: Optional[float] = Field(default=None, ge=5.0, le=3600.0)
    voice_deterrence_enabled: Optional[bool] = None
    voice_message: Optional[str] = Field(default=None, max_length=300)
    relay_webhook_url: Optional[str] = Field(default=None, max_length=500)
    relay_hold_seconds: Optional[int] = Field(default=None, ge=3, le=120)


class EBikeTestDetectRequest(BaseModel):
    elevator_id: str = "office-test-1"
    elevator_name: str = "办公室测试梯"
    detections: list[dict[str, Any]] = Field(
        default_factory=lambda: [{"class_id": 3, "label": "motorcycle", "confidence": 0.88}]
    )


class EscalationConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    timeout_seconds: Optional[float] = Field(default=None, ge=1.0, le=30.0)
    voice_call_enabled: Optional[bool] = None
    voice_call_provider: Optional[str] = None
    voice_call_webhook_url: Optional[str] = None
    voice_call_api_key: Optional[str] = None
    sms_enabled: Optional[bool] = None
    sms_provider: Optional[str] = None
    sms_webhook_url: Optional[str] = None
    sms_api_key: Optional[str] = None
    default_recipients: Optional[list[str] | str] = None


class EscalationTestRequest(BaseModel):
    channels: Optional[list[str]] = None
    recipients: Optional[list[str]] = None
    dry_run: bool = True
    elevator_name: str = "测试电梯 1 号"
    description: str = "管理员发起的升级链路联调测试"


class ActivateLicenseRequest(BaseModel):
    license_key: str = Field(..., min_length=10)


class WatchdogConfigPatch(BaseModel):
    enabled: Optional[bool] = None
    site_id: Optional[str] = Field(default=None, max_length=100)
    heartbeat_url: Optional[str] = Field(default=None, max_length=500)
    interval_seconds: Optional[int] = Field(default=None, ge=15, le=3600)
    secret_token: Optional[str] = Field(default=None, max_length=256)


# ---------- 1. Storage Maintenance & Backup ----------
@router.get("/storage/status")
async def get_storage_status(request: Request):
    return await run_in_threadpool(_storage_svc(request).get_status)


@router.put("/storage/policy")
async def update_storage_policy(
    req: StoragePolicyPatch,
    request: Request,
    _: None = Depends(require_write_access),
):
    policy = await run_in_threadpool(_storage_svc(request).update_policy, req.model_dump(exclude_none=True))
    return asdict(policy)


@router.post("/storage/cleanup")
async def trigger_storage_cleanup(
    request: Request,
    req: CleanupRunRequest = CleanupRunRequest(),
    _: None = Depends(require_write_access),
):
    return await run_in_threadpool(lambda: _storage_svc(request).run_cleanup(force_critical=req.force_critical))


@router.post("/storage/backup")
async def trigger_storage_backup(
    request: Request,
    _: None = Depends(require_write_access),
):
    return await run_in_threadpool(lambda: _storage_svc(request).create_backup(reason="manual"))


# ---------- 2. Multi-Admin RBAC ----------
@router.get("/rbac/accounts")
async def list_rbac_accounts(
    request: Request,
    _: None = Depends(require_write_access),
):
    items = await run_in_threadpool(_rbac_svc(request).list_accounts)
    return {"items": items}


@router.post("/rbac/accounts")
async def create_rbac_account(
    req: CreateRbacAccountRequest,
    request: Request,
    _: None = Depends(require_super_admin_access),
):
    try:
        return await run_in_threadpool(
            lambda: _rbac_svc(request).create_account(
                username=req.username,
                display_name=req.display_name,
                password=req.password,
                role=req.role,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/rbac/accounts/{account_id}")
async def update_rbac_account(
    account_id: str,
    req: UpdateRbacAccountRequest,
    request: Request,
    _: None = Depends(require_super_admin_access),
):
    try:
        return await run_in_threadpool(
            lambda: _rbac_svc(request).update_account(
                account_id,
                display_name=req.display_name,
                role=req.role,
                is_active=req.is_active,
                new_password=req.new_password,
            )
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/rbac/login")
async def rbac_login(req: RbacLoginRequest, request: Request):
    client_ip = getattr(getattr(request, "client", None), "host", None) or "local"
    try:
        return await run_in_threadpool(
            lambda: _rbac_svc(request).authenticate(
                username=req.username,
                password=req.password,
                client_key=str(client_ip),
            )
        )
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail="invalid_credentials") from exc


@router.post("/rbac/logout")
async def rbac_logout(request: Request):
    token = _extract_admin_session_token(request)
    if token:
        await run_in_threadpool(_rbac_svc(request).logout, token)
    return {"logged_out": True}


@router.get("/rbac/me")
async def rbac_me(request: Request):
    token = _extract_admin_session_token(request)
    session = await run_in_threadpool(_rbac_svc(request).verify_session, token) if token else None
    if not session:
        return {"authenticated": False}
    return {"authenticated": True, **session}


# ---------- 3. AI Accelerator & E-Bike Detection ----------
@router.get("/ai/accelerators")
async def get_ai_accelerators():
    return detect_accelerator_capabilities()


@router.get("/ebike/config")
async def get_ebike_config(request: Request):
    return await run_in_threadpool(_ebike_svc(request).get_state)


@router.put("/ebike/config")
async def update_ebike_config(
    req: EBikeConfigPatch,
    request: Request,
    _: None = Depends(require_write_access),
):
    settings = await run_in_threadpool(_ebike_svc(request).update_settings, req.model_dump(exclude_none=True))
    return {"settings": asdict(settings)}


@router.post("/ebike/test-detect")
async def test_ebike_detect(
    req: EBikeTestDetectRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    return await run_in_threadpool(
        lambda: _ebike_svc(request).process_detections(
            req.elevator_id,
            req.detections,
            elevator_name=req.elevator_name,
        )
    )


# ---------- 4. Voice Call & SMS Escalation ----------
@router.get("/escalation/config")
async def get_escalation_config(request: Request):
    return await run_in_threadpool(_escalation_svc(request).get_config)


@router.put("/escalation/config")
async def update_escalation_config(
    req: EscalationConfigPatch,
    request: Request,
    _: None = Depends(require_write_access),
):
    return await run_in_threadpool(_escalation_svc(request).update_config, req.model_dump(exclude_none=True))


@router.post("/escalation/test")
async def test_escalation(
    req: EscalationTestRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    return await run_in_threadpool(
        lambda: _escalation_svc(request).dispatch_escalation(
            {"id": "manual-test", "elevator_name": req.elevator_name, "description": req.description},
            channels=req.channels,
            recipients=req.recipients,
            dry_run=req.dry_run,
        )
    )


@router.get("/escalation/history")
async def get_escalation_history(request: Request, limit: int = 30):
    items = await run_in_threadpool(_escalation_svc(request).list_history, limit)
    return {"items": items}


# ---------- 5. Commercial License & Host Watchdog ----------
@router.get("/license/status")
async def get_license_status(request: Request):
    return await run_in_threadpool(_license_svc(request).get_status)


@router.post("/license/activate")
async def activate_license(
    req: ActivateLicenseRequest,
    request: Request,
    _: None = Depends(require_super_admin_access),
):
    try:
        return await run_in_threadpool(_license_svc(request).activate_license, req.license_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"license_invalid:{exc}") from exc


@router.get("/watchdog/status")
async def get_watchdog_status(request: Request):
    monitors = _active_monitor_count(request)
    return await run_in_threadpool(lambda: _watchdog_svc(request).get_status(active_monitors=monitors))


@router.put("/watchdog/config")
async def update_watchdog_config(
    req: WatchdogConfigPatch,
    request: Request,
    _: None = Depends(require_write_access),
):
    cfg = await run_in_threadpool(_watchdog_svc(request).update_config, req.model_dump(exclude_none=True))
    data = asdict(cfg)
    if data.get("secret_token"):
        data["secret_token"] = "***"
    return data


@router.post("/watchdog/heartbeat-now")
async def trigger_watchdog_heartbeat(
    request: Request,
    _: None = Depends(require_write_access),
):
    monitors = _active_monitor_count(request)
    return await run_in_threadpool(lambda: _watchdog_svc(request).send_heartbeat(active_monitors=monitors))


# ---------- 6. Camera Discovery & RTSP Templates ----------
class CameraDiscoverRequest(BaseModel):
    timeout_seconds: float = Field(default=1.5, ge=0.3, le=5.0)


class RtspTemplateRequest(BaseModel):
    ip: str = Field(..., min_length=3, max_length=120)
    username: str = "admin"
    password: str = ""
    vendor: str = "hikvision"
    channel: int = Field(default=1, ge=1, le=64)
    port: int = Field(default=554, ge=1, le=65535)


@router.post("/cameras/discover")
async def discover_cameras(
    req: CameraDiscoverRequest = CameraDiscoverRequest(),
    _: None = Depends(require_write_access),
):
    return await run_in_threadpool(lambda: discover_lan_cameras(timeout_seconds=req.timeout_seconds))


@router.post("/cameras/rtsp-templates")
async def generate_rtsp_templates(
    req: RtspTemplateRequest,
    _: None = Depends(require_write_access),
):
    return {
        "templates": build_rtsp_templates(
            req.ip,
            username=req.username,
            password=req.password,
            vendor=req.vendor,
            channel=req.channel,
            port=req.port,
        )
    }


# ---------- 7. Multi-Site Fleet, SLA CSV & 96333 Compliance ----------
class FleetHeartbeatIngest(BaseModel):
    site_id: str = ""
    telemetry: dict[str, Any] = Field(default_factory=dict)


@router.post("/fleet/heartbeat")
async def ingest_fleet_heartbeat(
    req: FleetHeartbeatIngest,
    request: Request,
    authorization: str | None = Header(default=None),
):
    expected_secret = await run_in_threadpool(lambda: _watchdog_svc(request).get_config().secret_token)
    if expected_secret:
        raw_auth = str(authorization or "").strip()
        if not raw_auth.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="invalid_heartbeat_token")
        provided = raw_auth[7:].strip()
        if not provided or not hmac.compare_digest(provided.encode(), expected_secret.encode()):
            raise HTTPException(status_code=401, detail="invalid_heartbeat_token")
    return await run_in_threadpool(lambda: _fleet_svc(request).record_site_heartbeat(req.site_id, req.telemetry))


@router.get("/fleet/overview")
async def get_fleet_overview(request: Request):
    return await run_in_threadpool(_fleet_svc(request).get_fleet_overview)


def _compute_sla(request: Request, days: int = 30) -> dict[str, Any]:
    runtime = getattr(getattr(request.app, "state", None), "runtime", None)
    alarm_svc = getattr(runtime, "alarm_service", None) if runtime else None
    elevator_svc = getattr(runtime, "elevator_service", None) if runtime else None
    alarms = alarm_svc.get_alarms(limit=50000) if alarm_svc else []
    elevators = elevator_svc.get_all_elevators() if elevator_svc else []
    return _fleet_svc(request).build_sla_report(alarms, elevators, days=days)


@router.get("/fleet/sla-report")
async def get_fleet_sla_report(request: Request, days: int = 30):
    return await run_in_threadpool(lambda: _compute_sla(request, days))


@router.get("/fleet/sla-report.csv")
async def export_fleet_sla_csv(request: Request, days: int = 30):
    report = await run_in_threadpool(lambda: _compute_sla(request, days))
    csv_bytes = _fleet_svc(request).export_sla_csv(report)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="elevator-sla-{days}d.csv"'},
    )


def _build_96333_payload(request: Request, limit: int = 50) -> dict[str, Any]:
    runtime = getattr(getattr(request.app, "state", None), "runtime", None)
    alarm_svc = getattr(runtime, "alarm_service", None) if runtime else None
    elevator_svc = getattr(runtime, "elevator_service", None) if runtime else None
    alarms = alarm_svc.get_alarms(limit=limit) if alarm_svc else []
    elevators_map = (
        {e.id: e.to_dict() for e in elevator_svc.get_all_elevators()}
        if elevator_svc
        else {}
    )
    fleet = _fleet_svc(request)
    events = []
    for item in alarms:
        d = item.to_dict() if hasattr(item, "to_dict") else dict(item)
        events.append(fleet.build_96333_event(d, elevators_map.get(d.get("elevator_id", ""))))
    return {"protocol": "CN-ELEVATOR-96333-V1", "count": len(events), "events": events}


@router.get("/fleet/96333-export")
async def export_96333_events(request: Request, limit: int = 50):
    return await run_in_threadpool(lambda: _build_96333_payload(request, limit=limit))


# ---------- 8. AI Model Hot-Update & Rollback ----------
class ModelRollbackRequest(BaseModel):
    slot: str


@router.get("/models/status")
async def get_models_status(request: Request):
    return await run_in_threadpool(_model_update_svc(request).get_status)


@router.post("/models/upload")
async def upload_ai_model(
    request: Request,
    slot: str = Query(...),
    filename: str = Query(default="model.onnx"),
    expected_sha256: str = Query(default=""),
    _: None = Depends(require_write_access),
):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_MODEL_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="model_too_large_max_128mb")
        except ValueError:
            pass
    content = await request.body()
    if len(content) > MAX_MODEL_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="model_too_large_max_128mb")
    try:
        return await run_in_threadpool(
            lambda: _model_update_svc(request).upload_model(
                slot,
                filename or "model.onnx",
                content,
                expected_sha256=expected_sha256,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/models/rollback")
async def rollback_ai_model(
    req: ModelRollbackRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    try:
        return await run_in_threadpool(lambda: _model_update_svc(request).rollback_model(req.slot))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
