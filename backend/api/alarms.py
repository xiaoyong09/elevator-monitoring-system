"""
Alarm management API routes.
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from ..models.alarm import AlarmStatus, AlarmType
from ..runtime_context import get_runtime_optional, set_runtime_component
from ..services.alarm_evidence_package_service import AlarmEvidencePackageService
from ..services.auth_service import require_write_access


router = APIRouter(prefix="/api/alarms", tags=["alarm_management"])


def get_alarm_service(request: Request = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.alarm_service is not None:
        return runtime.alarm_service
    return None


def set_alarm_service(service):
    set_runtime_component("alarm_service", service)


def _get_work_order_service(request: Request = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.work_order_service is not None:
        return runtime.work_order_service
    runtime_service = getattr(getattr(runtime, "elevator_service", None), "work_order_service", None)
    if runtime_service is not None:
        return runtime_service
    return None


def _require_alarm_service(service):
    if not service:
        raise HTTPException(status_code=500, detail="service_not_initialized")
    return service


def _is_path_within(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _resolve_alarm_image_path(service, image_reference: str) -> Path | None:
    reference = str(image_reference or "").strip()
    if not reference:
        return None
    lowered = reference.lower()
    if "://" in lowered or lowered.startswith("data:"):
        return None

    relative_path = Path(reference)
    if relative_path.is_absolute():
        return None

    runtime_root = Path(service.db.db_path).resolve(strict=False).parent.parent
    evidence_root = (runtime_root / "logs" / "alarms").resolve(strict=False)
    image_path = (runtime_root / relative_path).resolve(strict=False)
    if not _is_path_within(image_path, evidence_root):
        return None
    return image_path


def _resolve_alarm_video_path(service, video_reference: str) -> Path | None:
    return _resolve_alarm_image_path(service, video_reference)


class HandleAlarmRequest(BaseModel):
    handler: Optional[str] = None
    note: Optional[str] = None


class AlarmResponse(BaseModel):
    id: str
    elevator_id: str
    elevator_name: str
    alarm_type: str
    level: str
    status: str
    description: str
    location: str
    handler: str
    handle_note: str
    extra_data: Dict[str, Any]
    images: List[str]
    occurred_at: Optional[str]
    resolved_at: Optional[str]
    duration_seconds: int
    created_at: Optional[str]


class AlarmStatsResponse(BaseModel):
    total: int
    pending: int
    by_type: dict
    by_status: dict
    period_days: int


class AlarmTrendSummaryResponse(BaseModel):
    total: int
    pending: int
    resolved_or_closed: int
    average_daily: float
    peak_day: Dict[str, Any]


class AlarmTrendBucketResponse(BaseModel):
    date: str
    label: str
    total: int
    pending: int
    handling: int
    resolved: int
    closed: int
    by_type: Dict[str, int]


class AlarmTrendElevatorResponse(BaseModel):
    elevator_id: str
    elevator_name: str
    total: int


class AlarmTrendResponse(BaseModel):
    summary: AlarmTrendSummaryResponse
    series: List[AlarmTrendBucketResponse]
    by_type: Dict[str, int]
    by_status: Dict[str, int]
    top_elevators: List[AlarmTrendElevatorResponse]
    applied_filters: Dict[str, Any]


@router.get("", response_model=List[AlarmResponse])
async def list_alarms(
    elevator_id: Optional[str] = Query(None, description="elevator id"),
    status: Optional[str] = Query(None, description="alarm status"),
    alarm_type: Optional[str] = Query(None, description="alarm type"),
    start_date: Optional[str] = Query(None, description="start date"),
    end_date: Optional[str] = Query(None, description="end date"),
    limit: int = Query(100, ge=1, le=500),
    service=Depends(get_alarm_service),
):
    service = _require_alarm_service(service)
    status_enum = AlarmStatus(status) if status else None
    type_enum = AlarmType(alarm_type) if alarm_type else None
    alarms = service.get_alarms(
        elevator_id=elevator_id,
        status=status_enum,
        alarm_type=type_enum,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )
    return [alarm.to_dict() for alarm in alarms]


@router.get("/pending", response_model=List[AlarmResponse])
async def get_pending_alarms(service=Depends(get_alarm_service)):
    service = _require_alarm_service(service)
    return [alarm.to_dict() for alarm in service.get_pending_alarms()]


@router.get("/stats", response_model=AlarmStatsResponse)
async def get_alarm_stats(days: int = Query(30, ge=1, le=365), service=Depends(get_alarm_service)):
    service = _require_alarm_service(service)
    return service.get_stats(days)


@router.get("/trend", response_model=AlarmTrendResponse)
async def get_alarm_trend(
    days: int = Query(7, ge=1, le=90),
    elevator_id: Optional[str] = Query(None, description="elevator id"),
    status: Optional[str] = Query(None, description="alarm status"),
    alarm_type: Optional[str] = Query(None, description="alarm type"),
    start_date: Optional[str] = Query(None, description="start date"),
    end_date: Optional[str] = Query(None, description="end date"),
    service=Depends(get_alarm_service),
):
    service = _require_alarm_service(service)
    status_enum = AlarmStatus(status) if status else None
    type_enum = AlarmType(alarm_type) if alarm_type else None
    payload = service.get_trend(
        days=days,
        elevator_id=elevator_id,
        status=status_enum,
        alarm_type=type_enum,
        start_date=start_date,
        end_date=end_date,
    )
    payload["applied_filters"] = {
        "days": days,
        "elevator_id": elevator_id or "",
        "status": status or "",
        "alarm_type": alarm_type or "",
        "start_date": start_date or "",
        "end_date": end_date or "",
    }
    return payload


@router.get("/{alarm_id}", response_model=AlarmResponse)
async def get_alarm(alarm_id: str, service=Depends(get_alarm_service)):
    service = _require_alarm_service(service)
    alarm = service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="alarm_not_found")
    return alarm.to_dict()


@router.get("/{alarm_id}/images/{image_index}")
async def get_alarm_image(alarm_id: str, image_index: int, service=Depends(get_alarm_service)):
    service = _require_alarm_service(service)
    alarm = service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="alarm_not_found")

    if image_index < 0 or image_index >= len(alarm.images):
        raise HTTPException(status_code=404, detail="alarm_image_not_found")

    image_path = _resolve_alarm_image_path(service, alarm.images[image_index])
    if image_path is None:
        raise HTTPException(status_code=404, detail="alarm_image_not_found")
    if not image_path.exists():
        raise HTTPException(status_code=404, detail="alarm_image_file_not_found")

    return FileResponse(str(image_path), filename=image_path.name)


@router.get("/{alarm_id}/event-video")
async def get_alarm_event_video(alarm_id: str, service=Depends(get_alarm_service)):
    service = _require_alarm_service(service)
    alarm = service.get_alarm(alarm_id)
    if not alarm:
        raise HTTPException(status_code=404, detail="alarm_not_found")
    video = (alarm.extra_data or {}).get("event_video") or {}
    if not video.get("success") or not video.get("path"):
        raise HTTPException(status_code=404, detail="alarm_event_video_not_found")
    video_path = _resolve_alarm_video_path(service, str(video["path"]))
    if video_path is None or not video_path.exists():
        raise HTTPException(status_code=404, detail="alarm_event_video_not_found")
    return FileResponse(str(video_path), media_type="video/mp4", filename=video_path.name)


@router.post("/{alarm_id}/event-video/retry", response_model=AlarmResponse)
async def retry_alarm_event_video(
    alarm_id: str,
    request: Request,
    _: None = Depends(require_write_access),
):
    runtime = get_runtime_optional(request)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    if elevator_service is None:
        raise HTTPException(status_code=500, detail="elevator_service_not_initialized")
    try:
        alarm = elevator_service.retry_alarm_media(alarm_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if alarm is None:
        raise HTTPException(status_code=404, detail="alarm_not_found")
    return alarm.to_dict()


@router.get("/{alarm_id}/evidence-package.zip")
async def get_alarm_evidence_package(
    alarm_id: str,
    request: Request,
    service=Depends(get_alarm_service),
):
    service = _require_alarm_service(service)
    runtime = get_runtime_optional(request)
    package_service = AlarmEvidencePackageService(
        service,
        work_order_service=_get_work_order_service(request),
        system_config=getattr(runtime, "system_config", None),
    )
    try:
        payload = await run_in_threadpool(package_service.export_alarm_package, alarm_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="alarm_not_found")
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "alarm_evidence_package_failed",
                "message": "alarm evidence package export failed",
                "error": str(exc),
            },
        ) from exc

    filename = f"alarm-{alarm_id}-evidence-package.zip"
    return Response(
        content=payload,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(len(payload)),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{alarm_id}/start-handle")
async def start_handle_alarm(
    alarm_id: str,
    req: HandleAlarmRequest,
    service=Depends(get_alarm_service),
    _: None = Depends(require_write_access),
):
    service = _require_alarm_service(service)
    if not service.start_handle(alarm_id, req.handler or "", req.note or ""):
        raise HTTPException(status_code=404, detail="alarm_not_found")
    return {"message": "alarm_handle_started", "alarm_id": alarm_id}


@router.post("/{alarm_id}/resolve")
async def resolve_alarm(
    alarm_id: str,
    req: HandleAlarmRequest,
    service=Depends(get_alarm_service),
    _: None = Depends(require_write_access),
):
    service = _require_alarm_service(service)
    if not service.resolve_alarm(alarm_id, req.handler or "", req.note or ""):
        raise HTTPException(status_code=404, detail="alarm_not_found")
    return {"message": "alarm_resolved", "alarm_id": alarm_id}


@router.post("/{alarm_id}/close")
async def close_alarm(
    alarm_id: str,
    service=Depends(get_alarm_service),
    _: None = Depends(require_write_access),
):
    service = _require_alarm_service(service)
    if not service.close_alarm(alarm_id):
        raise HTTPException(status_code=404, detail="alarm_not_found")
    return {"message": "alarm_closed", "alarm_id": alarm_id}
