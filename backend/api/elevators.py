"""
Elevator management API routes.
"""

from datetime import datetime
import base64
from pathlib import Path
import time
import copy
from typing import List, Optional

import cv2
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from .config import get_config
from ..runtime_context import get_runtime_optional, set_runtime_component
from ..services.audit_service import append_audit_event
from ..services.auth_service import require_write_access
from ..services.recognition_profile_service import RecognitionProfileService
from ..services.validation_workbench_service import ValidationWorkbenchService
from ..utils.preview_cache import PreviewCache


router = APIRouter(prefix="/api/elevators", tags=["电梯管理"])

def get_elevator_service(request: Request | None = None):
    runtime = get_runtime_optional(request)
    if runtime and runtime.elevator_service is not None:
        return runtime.elevator_service
    return None


def set_elevator_service(service):
    set_runtime_component("elevator_service", service)


def _field_feedback_samples(request: Request) -> list[dict]:
    runtime = get_runtime_optional(request)
    root = Path(runtime.runtime_root) if runtime and runtime.runtime_root else Path(__file__).resolve().parents[2]
    return ValidationWorkbenchService(root / "data" / "validation").get_manifest("field-feedback")["manifest"]["samples"]


def monitor_error(code: str, message: str, diagnostics: dict, status_code: int):
    if code == "monitor_start_failed":
        message = _build_monitor_start_failure_message(diagnostics)

    raise HTTPException(
        status_code=status_code,
        detail={
            "code": code,
            "message": message,
            "diagnostics": diagnostics,
        },
    )


def _build_monitor_start_failure_message(diagnostics: dict) -> str:
    diagnostics = diagnostics or {}
    summary = str(diagnostics.get("summary") or "").strip()
    last_error = str(diagnostics.get("last_error") or "").strip()

    if last_error == "rtsp_url_missing":
        return "无法启动监控：缺少 RTSP 地址"

    if diagnostics.get("stream_runtime_support") is False:
        stream_summary = str(diagnostics.get("stream_self_check_summary") or summary).strip()
        if stream_summary:
            return f"无法启动监控：{stream_summary}，请查看现场诊断"
        return "无法启动监控：当前地址不是系统可直连的视频流，请查看现场诊断"

    if last_error in {"rtsp_connect_failed", "capture_not_open"}:
        if "视频流" in summary:
            return f"无法启动监控：{summary}，请查看现场诊断"
        return "无法启动监控：视频流打开失败，请查看现场诊断"

    if summary:
        return f"无法启动监控：{summary}，请查看现场诊断"

    return "无法启动监控：视频流打开失败，请查看现场诊断"


def _monitor_runtime_config_to_dict(monitor) -> dict:
    config = monitor.config
    return {
        "suspect_threshold": config.suspect_threshold,
        "tip_notification_time": config.tip_notification_time,
        "door_block_time": config.door_block_time,
        "door_stable_time": config.door_stable_time,
        "door_variance_threshold": config.door_variance_threshold,
        "flow_threshold": config.flow_threshold,
        "floor_display_stable_stop_seconds": getattr(config, "floor_display_stable_stop_seconds", 2.0),
        "consecutive_frames": config.door_consecutive_frames,
        "door_cycle_window_seconds": getattr(config, "door_cycle_window_seconds", 120),
        "door_cycle_count_threshold": getattr(config, "door_cycle_count_threshold", 3),
        "door_cycle_cooldown": getattr(config, "door_cycle_cooldown", 120),
        "motion_region_min_active_count": getattr(config, "motion_region_min_active_count", 1),
        "evidence_short_window_seconds": getattr(config, "evidence_short_window_seconds", 3.0),
        "evidence_review_window_seconds": getattr(config, "evidence_review_window_seconds", 8.0),
        "ai_result_max_age_seconds": getattr(config, "ai_result_max_age_seconds", 3.0),
    }


def _media_no_cache_headers() -> dict:
    return {
        "Cache-Control": "no-store, no-cache, must-revalidate, private",
        "Pragma": "no-cache",
        "Expires": "0",
        "X-Accel-Buffering": "no",
    }


def _normalize_jpeg_quality(quality: int | None) -> int:
    try:
        value = int(quality)
    except (TypeError, ValueError):
        value = 80
    return max(40, min(95, value))


def _normalize_snapshot_max_width(max_width: int | None) -> int | None:
    if max_width is None:
        return None

    try:
        value = int(max_width)
    except (TypeError, ValueError):
        return None

    if value <= 0:
        return None

    return max(32, min(1920, value))


def _encode_jpeg_frame(frame, *, max_width: int | None = None, quality: int = 80):
    if frame is None:
        return None, None

    resized = False
    output_frame = frame
    requested_width = _normalize_snapshot_max_width(max_width)
    jpeg_quality = _normalize_jpeg_quality(quality)

    try:
        frame_height, frame_width = output_frame.shape[:2]
    except (AttributeError, ValueError):
        return None, None

    if requested_width is not None and frame_width > requested_width:
        target_height = max(1, int(round(frame_height * (requested_width / float(frame_width)))))
        output_frame = cv2.resize(
            output_frame,
            (requested_width, target_height),
            interpolation=cv2.INTER_AREA,
        )
        resized = True

    ok, buffer = cv2.imencode(
        ".jpg",
        output_frame,
        [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality],
    )
    if not ok:
        return None, None

    encoded_height, encoded_width = output_frame.shape[:2]
    return buffer, {
        "resized": resized,
        "width": encoded_width,
        "height": encoded_height,
        "quality": jpeg_quality,
    }


def _encode_preview(source, marker, frame, *, max_width, quality):
    cache = getattr(source, "preview_cache", None)
    if isinstance(cache, PreviewCache) and marker is not None:
        return cache.encode(marker, frame, _encode_jpeg_frame,
                            max_width=_normalize_snapshot_max_width(max_width),
                            quality=_normalize_jpeg_quality(quality))
    return _encode_jpeg_frame(frame, max_width=max_width, quality=quality)


def _monitor_is_running(monitor) -> bool:
    try:
        return bool(monitor and monitor.is_running())
    except Exception:
        return False


def generate_mjpeg_stream(monitor, *, max_width: int | None = 960, quality: int = 70, min_interval: float = 0.15):
    last_frame_at = None
    last_sent_at = 0.0

    while _monitor_is_running(monitor):
        try:
            if isinstance(getattr(monitor, "preview_cache", None), PreviewCache):
                frame, current_frame_at = monitor.preview_sample()
            else:
                frame = monitor.get_latest_frame()
                current_frame_at = monitor.get_diagnostics().get("last_frame_at")
        except Exception:
            break

        if frame is None or not current_frame_at or current_frame_at == last_frame_at:
            time.sleep(0.1)
            continue

        now = time.monotonic()
        remaining = min_interval - (now - last_sent_at)
        if remaining > 0:
            time.sleep(remaining)

        buffer, _metadata = _encode_preview(
            monitor, current_frame_at, frame,
            max_width=max_width,
            quality=quality,
        )
        if buffer is None:
            time.sleep(0.1)
            continue

        last_frame_at = current_frame_at
        last_sent_at = time.monotonic()
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n\r\n" + buffer.tobytes() + b"\r\n"
        )


def generate_live_mjpeg_stream(source, *, target_fps: int = 45, max_width: int = 1280, quality: int = 70):
    last_marker = None
    last_sent_at = 0.0
    try:
        fps = max(1, min(60, int(target_fps)))
    except (TypeError, ValueError):
        fps = 45
    min_interval = 1.0 / fps

    try:
        source.acquire(target_fps=fps)
    except TypeError:
        source.acquire()
    try:
        while True:
            try:
                frame, marker = source.wait_for_frame(last_marker, timeout_seconds=2.0, copy=False)
            except TypeError:
                frame, marker = source.wait_for_frame(last_marker, timeout_seconds=2.0)
            if frame is None:
                if source.get_status().get("state") == "stopped":
                    break
                time.sleep(0.1)
                continue

            now = time.monotonic()
            remaining = min_interval - (now - last_sent_at)
            if remaining > 0:
                time.sleep(remaining)

            encoder = getattr(source, "get_encoded_jpeg", None)
            if callable(encoder):
                jpeg_bytes = encoder(
                    frame,
                    marker,
                    _encode_jpeg_frame,
                    max_width=_normalize_snapshot_max_width(max_width),
                    quality=_normalize_jpeg_quality(quality),
                )
            else:
                buffer, _metadata = _encode_preview(
                    source,
                    marker,
                    frame,
                    max_width=max_width,
                    quality=quality,
                )
                jpeg_bytes = buffer.tobytes() if buffer is not None else None

            if not jpeg_bytes:
                time.sleep(0.1)
                continue

            last_marker = marker
            last_sent_at = time.monotonic()
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + jpeg_bytes + b"\r\n"
            )
    finally:
        try:
            source.release(target_fps=fps)
        except TypeError:
            source.release()


class ROIPositionRequest(BaseModel):
    x: int
    y: int
    width: int
    height: int
    type: str = "door"
    name: str = ""
    frame_width: Optional[int] = None
    frame_height: Optional[int] = None


class ElevatorConfigRequest(BaseModel):
    suspect_threshold: int = 90
    tip_notification_time: int = 20
    door_block_time: int = 60
    door_stable_time: int = 3
    door_variance_threshold: float = 500.0
    flow_threshold: float = 0.5
    floor_display_stable_stop_seconds: float = 2.0
    consecutive_frames: int = 5
    door_cycle_window_seconds: int = 120
    door_cycle_count_threshold: int = 3
    door_cycle_cooldown: int = 120
    motion_region_min_active_count: int = Field(default=1, ge=1, le=8)
    evidence_short_window_seconds: float = Field(default=3.0, ge=0.5, le=20.0)
    evidence_review_window_seconds: float = Field(default=8.0, ge=1.0, le=60.0)
    ai_result_max_age_seconds: float = Field(default=3.0, ge=0.5, le=20.0)


class CreateElevatorRequest(BaseModel):
    name: str = Field(..., description="电梯名称")
    rtsp_url: str = Field(..., description="RTSP 流地址")
    location: str = Field(default="", description="位置描述")
    building: str = Field(default="", description="楼栋")
    floor: str = Field(default="", description="楼层")
    camera_ip: str = Field(default="", description="摄像头 IP")
    camera_port: int = Field(default=554, description="摄像头端口")
    camera_vendor: str = Field(default="", description="摄像头厂商")
    camera_model: str = Field(default="", description="摄像头型号")
    has_audio: bool = Field(default=True, description="是否支持音频")
    assignee_id: str = Field(default="", description="责任人 ID")
    config: Optional[ElevatorConfigRequest] = None


class UpdateElevatorRequest(BaseModel):
    name: Optional[str] = None
    rtsp_url: Optional[str] = None
    location: Optional[str] = None
    building: Optional[str] = None
    floor: Optional[str] = None
    camera_ip: Optional[str] = None
    camera_port: Optional[int] = None
    camera_vendor: Optional[str] = None
    camera_model: Optional[str] = None
    has_audio: Optional[bool] = None
    assignee_id: Optional[str] = None
    config: Optional[ElevatorConfigRequest] = None
    rois: Optional[List[ROIPositionRequest]] = None


class ElevatorResponse(BaseModel):
    id: str
    name: str
    location: str
    building: str
    floor: str
    state: str
    is_online: bool
    camera_ip: str
    camera_port: int
    camera_vendor: str
    camera_model: str
    rtsp_url: str
    has_audio: bool
    assignee_id: str
    config: dict
    last_calibration: Optional[dict] = None
    rois: List[dict]
    created_at: Optional[str]
    updated_at: Optional[str]


class ElevatorStatusResponse(BaseModel):
    id: str
    name: str
    location: str
    state: str
    is_online: bool
    fps: int
    detection: Optional[dict] = None
    updated_at: Optional[str]


class DoorBaselineConfirmRequest(BaseModel):
    note: str = ""


@router.get("", response_model=List[ElevatorResponse])
async def list_elevators(request: Request):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    elevators = service.get_all_elevators()
    return [
        {
            **elevator.to_dict(),
            "is_online": service.is_monitor_running(elevator.id),
            "state": elevator.state.value,
        }
        for elevator in elevators
    ]


@router.get("/status", response_model=List[ElevatorStatusResponse])
async def list_elevator_status(request: Request):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    return service.get_all_status()


@router.get("/{elevator_id}", response_model=ElevatorResponse)
async def get_elevator(elevator_id: str, request: Request):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    existing = service.get_elevator(elevator_id)
    if not existing:
        raise HTTPException(status_code=404, detail="电梯不存在")
    elevator = copy.deepcopy(existing)

    return {
        **elevator.to_dict(),
        "is_online": service.is_monitor_running(elevator_id),
        "state": elevator.state.value,
    }


@router.post("", response_model=ElevatorResponse)
async def create_elevator(req: CreateElevatorRequest, request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    license_state = getattr(getattr(request, "app", None), "state", None)
    license_service = getattr(license_state, "license_service", None)
    if license_service is None:
        from ..runtime_context import get_runtime_optional
        from ..services.license_service import LicenseService

        runtime = get_runtime_optional(request)
        rt_root = getattr(runtime, "runtime_root", None)
        if rt_root is None and getattr(getattr(service, "db", None), "db_path", None):
            from pathlib import Path
            rt_root = Path(service.db.db_path).resolve().parent.parent
        if rt_root is not None:
            license_service = LicenseService(rt_root)

    try:
        elevator = await run_in_threadpool(
            service.create_elevator,
            name=req.name,
            rtsp_url=req.rtsp_url,
            location=req.location,
            building=req.building,
            floor=req.floor,
            camera_ip=req.camera_ip,
            camera_port=req.camera_port,
            camera_vendor=req.camera_vendor,
            camera_model=req.camera_model,
            has_audio=req.has_audio,
            assignee_id=req.assignee_id,
            license_service=license_service,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    if req.config:
        from ..models.elevator import ElevatorConfig as ElevatorConfigModel

        elevator.config = ElevatorConfigModel(
            suspect_threshold=req.config.suspect_threshold,
            tip_notification_time=req.config.tip_notification_time,
            door_block_time=req.config.door_block_time,
            door_stable_time=req.config.door_stable_time,
            door_variance_threshold=req.config.door_variance_threshold,
            flow_threshold=req.config.flow_threshold,
            floor_display_stable_stop_seconds=req.config.floor_display_stable_stop_seconds,
            consecutive_frames=req.config.consecutive_frames,
            door_cycle_window_seconds=req.config.door_cycle_window_seconds,
            door_cycle_count_threshold=req.config.door_cycle_count_threshold,
            door_cycle_cooldown=req.config.door_cycle_cooldown,
            motion_region_min_active_count=req.config.motion_region_min_active_count,
            evidence_short_window_seconds=req.config.evidence_short_window_seconds,
            evidence_review_window_seconds=req.config.evidence_review_window_seconds,
            ai_result_max_age_seconds=req.config.ai_result_max_age_seconds,
        )
        await run_in_threadpool(service.update_elevator, elevator)

    return {
        **elevator.to_dict(),
        "is_online": False,
        "state": elevator.state.value,
    }


@router.put("/{elevator_id}", response_model=ElevatorResponse)
async def update_elevator(
    elevator_id: str,
    req: UpdateElevatorRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    existing = service.get_elevator(elevator_id)
    if not existing:
        raise HTTPException(status_code=404, detail="电梯不存在")
    elevator = copy.deepcopy(existing)

    from ..models.elevator import ElevatorConfig as ElevatorConfigModel, ROIPosition

    previous_config = ElevatorConfigModel.from_dict(elevator.config.to_dict())
    previous_door_roi = elevator.get_roi("door")
    if previous_door_roi is not None:
        previous_door_roi = ROIPosition(
            x=previous_door_roi.x,
            y=previous_door_roi.y,
            width=previous_door_roi.width,
            height=previous_door_roi.height,
            type=previous_door_roi.type,
            name=previous_door_roi.name,
        )

    if req.name is not None:
        elevator.name = req.name
    if req.rtsp_url is not None:
        elevator.rtsp_url = req.rtsp_url
    if req.location is not None:
        elevator.location = req.location
    if req.building is not None:
        elevator.building = req.building
    if req.floor is not None:
        elevator.floor = req.floor
    if req.camera_ip is not None:
        elevator.camera_ip = req.camera_ip
    if req.camera_port is not None:
        elevator.camera_port = req.camera_port
    if req.camera_vendor is not None:
        elevator.camera_vendor = req.camera_vendor
    if req.camera_model is not None:
        elevator.camera_model = req.camera_model
    if req.has_audio is not None:
        elevator.has_audio = req.has_audio
    if req.assignee_id is not None:
        elevator.assignee_id = req.assignee_id

    if req.config:
        from ..models.elevator import ElevatorConfig as ElevatorConfigModel

        elevator.config = ElevatorConfigModel(
            suspect_threshold=req.config.suspect_threshold,
            tip_notification_time=req.config.tip_notification_time,
            door_block_time=req.config.door_block_time,
            door_stable_time=req.config.door_stable_time,
            door_variance_threshold=req.config.door_variance_threshold,
            flow_threshold=req.config.flow_threshold,
            floor_display_stable_stop_seconds=req.config.floor_display_stable_stop_seconds,
            consecutive_frames=req.config.consecutive_frames,
            door_cycle_window_seconds=req.config.door_cycle_window_seconds,
            door_cycle_count_threshold=req.config.door_cycle_count_threshold,
            door_cycle_cooldown=req.config.door_cycle_cooldown,
            motion_region_min_active_count=req.config.motion_region_min_active_count,
            evidence_short_window_seconds=req.config.evidence_short_window_seconds,
            evidence_review_window_seconds=req.config.evidence_review_window_seconds,
            ai_result_max_age_seconds=req.config.ai_result_max_age_seconds,
        )

    if req.rois is not None:
        elevator.rois = [ROIPosition(**roi.model_dump()) for roi in req.rois]

    service.update_door_baseline_tracking(
        elevator,
        baseline_config=previous_config,
        baseline_door_roi=previous_door_roi,
    )
    await run_in_threadpool(service.update_elevator, elevator)
    return {
        **elevator.to_dict(),
        "is_online": service.is_monitor_running(elevator_id),
        "state": elevator.state.value,
    }


@router.delete("/{elevator_id}")
async def delete_elevator(elevator_id: str, request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    if not await run_in_threadpool(service.delete_elevator, elevator_id):
        raise HTTPException(status_code=404, detail="电梯不存在")
    return {"message": "电梯已删除"}


@router.post("/{elevator_id}/start")
async def start_monitor(elevator_id: str, request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    existing = service.get_elevator(elevator_id)
    if not existing:
        raise HTTPException(status_code=404, detail="电梯不存在")
    elevator = copy.deepcopy(existing)

    if not await run_in_threadpool(service.start_monitor, elevator_id):
        diagnostics = service.get_monitor_diagnostics(elevator_id)
        monitor_error(
            "monitor_start_failed",
            "无法启动监控，请检查 RTSP 地址",
            diagnostics,
            400,
        )
    return {"message": "监控已启动", "elevator_id": elevator_id}


@router.post("/{elevator_id}/stop")
async def stop_monitor(elevator_id: str, request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    await run_in_threadpool(service.stop_monitor, elevator_id)
    return {"message": "监控已停止", "elevator_id": elevator_id}


@router.post("/{elevator_id}/restart")
async def restart_monitor(elevator_id: str, request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    if not await run_in_threadpool(service.restart_monitor, elevator_id):
        raise HTTPException(status_code=400, detail="无法重启监控")
    return {"message": "监控已重启", "elevator_id": elevator_id}


@router.get("/{elevator_id}/stats")
async def get_elevator_stats(elevator_id: str, request: Request):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    stats = service.get_elevator_stats(elevator_id)
    if stats is None:
        raise HTTPException(status_code=404, detail="监控未启动")
    return stats


@router.get("/{elevator_id}/diagnostics")
async def get_elevator_diagnostics(elevator_id: str, request: Request):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    diagnostics = service.get_monitor_diagnostics(elevator_id)
    if not diagnostics.get("elevator_exists"):
        raise HTTPException(status_code=404, detail="电梯不存在")
    return diagnostics


@router.get("/{elevator_id}/snapshot")
async def get_elevator_snapshot(
    elevator_id: str,
    request: Request,
    include_stale: bool = False,
    max_width: Optional[int] = Query(default=None, ge=1, le=4096),
    quality: int = Query(default=80, ge=1, le=100),
):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    monitor = service.get_monitor(elevator_id)
    if not monitor:
        monitor_error(
            "monitor_not_started",
            "监控未启动",
            service.get_monitor_diagnostics(elevator_id),
            404,
        )

    marker = None
    try:
        if isinstance(getattr(monitor, "preview_cache", None), PreviewCache):
            frame, marker = monitor.preview_sample(include_stale)
        else:
            frame = monitor.get_latest_frame(include_stale=include_stale)
    except TypeError:
        try:
            frame = monitor.get_latest_frame()
        except Exception as exc:
            try:
                diagnostics = service.get_monitor_diagnostics(elevator_id)
            except Exception:
                diagnostics = {}
            diagnostics["snapshot_error"] = str(exc)
            monitor_error(
                "snapshot_read_failed",
                "snapshot read failed",
                diagnostics,
                503,
            )
    except Exception as exc:
        try:
            diagnostics = service.get_monitor_diagnostics(elevator_id)
        except Exception:
            diagnostics = {}
        diagnostics["snapshot_error"] = str(exc)
        monitor_error(
            "snapshot_read_failed",
            "snapshot read failed",
            diagnostics,
            503,
        )
    if frame is None:
        diagnostics = service.get_monitor_diagnostics(elevator_id)
        monitor_error(
            "frame_unavailable",
            "暂无可用画面",
            diagnostics,
            404,
        )

    try:
        buffer, metadata = await run_in_threadpool(
            _encode_preview,
            monitor, marker, frame,
            max_width=max_width,
            quality=quality,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "snapshot_encode_failed",
                "message": "snapshot encode failed",
                "error": str(exc),
            },
        ) from exc
    if buffer is None:
        raise HTTPException(status_code=500, detail="快照编码失败")
    headers = _media_no_cache_headers()
    headers["X-Snapshot-Resized"] = str(bool(metadata and metadata["resized"])).lower()
    if metadata:
        headers["X-Snapshot-Width"] = str(metadata["width"])
        headers["X-Snapshot-Height"] = str(metadata["height"])
        headers["X-Snapshot-Quality"] = str(metadata["quality"])
    if include_stale:
        diagnostics = service.get_monitor_diagnostics(elevator_id)
        headers["X-Frame-Stale"] = str(not bool(diagnostics.get("latest_frame_available"))).lower()
        if diagnostics.get("last_frame_at"):
            headers["X-Last-Frame-At"] = str(diagnostics.get("last_frame_at"))
        if diagnostics.get("last_frame_age_seconds") is not None:
            headers["X-Last-Frame-Age-Seconds"] = str(diagnostics.get("last_frame_age_seconds"))
    return Response(
        content=buffer.tobytes(),
        media_type="image/jpeg",
        headers=headers,
    )


@router.get('/{elevator_id}/decision-sample')
async def get_decision_sample(
    elevator_id: str,
    request: Request,
    include_image: bool = Query(default=True),
):
    service = get_elevator_service(request)
    monitor = service.get_monitor(elevator_id) if service else None
    getter = getattr(monitor, 'get_decision_sample', None)
    sample = getter() if callable(getter) else None
    if sample is None:
        raise HTTPException(404, '尚无可用的同步判定画面，请等待新采样')
    frame = sample.pop('frame')
    captured = datetime.fromisoformat(sample['captured_at'])
    sample['age_seconds'] = max(0.0, (datetime.now() - captured).total_seconds())
    if not include_image:
        sample['image'] = None
        return sample
    buffer, _ = await run_in_threadpool(_encode_jpeg_frame, frame, max_width=1280, quality=80)
    if buffer is None:
        raise HTTPException(503, '同步判定画面编码失败')
    sample['image'] = 'data:image/jpeg;base64,' + base64.b64encode(buffer.tobytes()).decode('ascii')
    return sample


@router.get("/{elevator_id}/preview.mjpg")
async def get_elevator_preview_stream(elevator_id: str, request: Request):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    monitor = service.get_monitor(elevator_id)
    if not monitor:
        monitor_error(
            "monitor_not_started",
            "监控未启动",
            service.get_monitor_diagnostics(elevator_id),
            404,
        )

    return StreamingResponse(
        generate_mjpeg_stream(monitor),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers=_media_no_cache_headers(),
    )


@router.get('/{elevator_id}/floor-display-sample')
async def inspect_floor_display(elevator_id: str, request: Request):
    service = get_elevator_service(request)
    monitor = service.get_monitor(elevator_id) if service else None
    getter = getattr(monitor,'get_decision_sample',None)
    sample = getter() if callable(getter) else None
    if sample is None:
        raise HTTPException(404,'暂无有效判定帧，不能用其他时刻画面检查楼层区')
    captured = datetime.fromisoformat(sample['captured_at'])
    if (datetime.now()-captured).total_seconds() > 3:
        raise HTTPException(409,'判定帧已过期，请恢复视频后检查楼层区')
    floor = (sample.get('stats') or {}).get('floor_display') or {}
    roi = floor.get('roi') or {}
    frame = sample['frame']
    x,y,w,h = (int(roi.get(key,0)) for key in ('x','y','width','height'))
    if x<0 or y<0 or w<=0 or h<=0 or x+w>frame.shape[1] or y+h>frame.shape[0]:
        raise HTTPException(409,'楼层显示ROI未配置或该采样的区域无效')
    buffer,_ = await run_in_threadpool(_encode_jpeg_frame,frame[y:y+h,x:x+w],max_width=None,quality=95)
    if buffer is None:
        raise HTTPException(503,'楼层区原图编码失败')
    return dict(frame_id=sample['frame_id'],captured_at=sample['captured_at'],
        source_width=frame.shape[1],source_height=frame.shape[0],roi=roi,quality=floor.get('quality') or {},
        backend='pixel_change_not_digit_ocr',digit_ocr_available=False,
        image='data:image/jpeg;base64,'+base64.b64encode(buffer.tobytes()).decode('ascii'))


@router.get("/{elevator_id}/live.mjpg")
async def get_elevator_live_preview_stream(
    elevator_id: str,
    request: Request,
    target_fps: Optional[int] = Query(default=None, ge=1, le=60),
    max_width: Optional[int] = Query(default=None, ge=1, le=4096),
    quality: Optional[int] = Query(default=None, ge=1, le=100),
):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    elevator = service.get_elevator(elevator_id)
    if not elevator:
        raise HTTPException(status_code=404, detail="elevator_not_found")

    if getattr(service.system_config, "live_preview_enabled", True) is False:
        diagnostics = service.get_monitor_diagnostics(elevator_id)
        diagnostics["live_preview_enabled"] = bool(
            getattr(service.system_config, "live_preview_enabled", True)
        )
        diagnostics["live_preview_available"] = False
        monitor_error(
            "live_stream_unavailable",
            "live preview stream unavailable",
            diagnostics,
            404,
        )

    monitor = service.get_monitor(elevator_id)
    monitor_running = _monitor_is_running(monitor)
    if monitor_running:
        settings = service._build_live_preview_settings(
            target_fps=target_fps,
            max_width=max_width,
            quality=quality,
        )
        source = None
    else:
        live_source = service.get_live_preview_source(
            elevator_id,
            target_fps=target_fps,
            max_width=max_width,
            quality=quality,
        )
        if not live_source:
            diagnostics = service.get_monitor_diagnostics(elevator_id)
            diagnostics["live_preview_enabled"] = bool(
                getattr(service.system_config, "live_preview_enabled", True)
            )
            diagnostics["live_preview_available"] = False
            monitor_error(
                "live_stream_unavailable",
                "live preview stream unavailable",
                diagnostics,
                404,
            )
        source, settings = live_source

    headers = _media_no_cache_headers()
    # When detection is already running, reuse its newest decoded frame. A
    # second RTSP session for the operator preview can exceed camera/NVR
    # connection limits and is especially fragile with low-resolution substreams.
    if monitor_running:
        headers["X-Preview-Channel"] = "monitor-shared"
        headers["X-Preview-Target-Fps"] = str(settings.target_fps)
        headers["X-Preview-Max-Width"] = str(settings.max_width)
        headers["X-Preview-Quality"] = str(settings.quality)
        return StreamingResponse(
            generate_mjpeg_stream(
                monitor,
                max_width=settings.max_width,
                quality=settings.quality,
                min_interval=1.0 / max(1, settings.target_fps),
            ),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers=headers,
        )

    headers["X-Preview-Channel"] = "live-fallback"
    headers["X-Preview-Target-Fps"] = str(settings.target_fps)
    headers["X-Preview-Max-Width"] = str(settings.max_width)
    headers["X-Preview-Quality"] = str(settings.quality)

    return StreamingResponse(
        generate_live_mjpeg_stream(
            source,
            target_fps=settings.target_fps,
            max_width=settings.max_width,
            quality=settings.quality,
        ),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers=headers,
    )


class EmptyDoorwayRequest(BaseModel):
    confirmed_empty: bool = False


@router.post('/{elevator_id}/doorway-baseline')
async def capture_doorway_baseline(elevator_id: str, payload: EmptyDoorwayRequest, request: Request,
                                   _: None = Depends(require_write_access)):
    if not payload.confirmed_empty:
        raise HTTPException(400, detail='请先现场确认门已打开且门口无人员、物体和异物')
    service = get_elevator_service(request)
    monitor = service.get_monitor(elevator_id) if service else None
    if monitor is None:
        raise HTTPException(400, detail='请先启动该电梯监控')
    try:
        result = await run_in_threadpool(monitor.capture_verified_empty_doorway)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
    return {'message': '空门口参考已保存；请放入测试目标并重新开始计时', **result}


@router.post("/{elevator_id}/calibrate")
async def calibrate_elevator(elevator_id: str, request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")

    existing = service.get_elevator(elevator_id)
    if not existing:
        raise HTTPException(status_code=404, detail="电梯不存在")
    elevator = copy.deepcopy(existing)

    monitor = service.get_monitor(elevator_id)
    if not monitor:
        monitor_error(
            "monitor_not_started",
            "监控未启动，无法校准",
            service.get_monitor_diagnostics(elevator_id),
            400,
        )

    frame = monitor.get_latest_frame()
    if frame is None:
        monitor_error(
            "frame_unavailable",
            "当前无可用画面，无法校准",
            service.get_monitor_diagnostics(elevator_id),
            400,
        )

    sample_frames = await run_in_threadpool(
        monitor.collect_calibration_frames,
        duration_seconds=10.0,
        sample_count=30,
    )
    if len(sample_frames) < 10:
        monitor_error(
            "calibration_samples_insufficient",
            "可用于校准的实时采样帧不足，请保持监控运行并等待画面稳定后重试",
            service.get_monitor_diagnostics(elevator_id),
            400,
        )
    previous_config = _monitor_runtime_config_to_dict(monitor)
    try:
        await run_in_threadpool(monitor.auto_calibrate, sample_frames)
    except Exception:
        diagnostics = service.get_monitor_diagnostics(elevator_id)
        diagnostics["last_error"] = "calibration_runtime_error"
        monitor_error(
            "calibration_runtime_error",
            "自动校准执行异常，请导出诊断并检查后端日志",
            diagnostics,
            500,
        )

    from ..models.elevator import ElevatorCalibration, ElevatorConfig as ElevatorConfigModel

    runtime_config = _monitor_runtime_config_to_dict(monitor)
    elevator.config = ElevatorConfigModel(
        suspect_threshold=runtime_config["suspect_threshold"],
        tip_notification_time=runtime_config["tip_notification_time"],
        door_block_time=runtime_config["door_block_time"],
        door_stable_time=runtime_config["door_stable_time"],
        door_variance_threshold=runtime_config["door_variance_threshold"],
        flow_threshold=runtime_config["flow_threshold"],
        floor_display_stable_stop_seconds=runtime_config["floor_display_stable_stop_seconds"],
        consecutive_frames=runtime_config["consecutive_frames"],
        door_cycle_window_seconds=runtime_config["door_cycle_window_seconds"],
        door_cycle_count_threshold=runtime_config["door_cycle_count_threshold"],
        door_cycle_cooldown=runtime_config["door_cycle_cooldown"],
        motion_region_min_active_count=runtime_config["motion_region_min_active_count"],
        evidence_short_window_seconds=runtime_config["evidence_short_window_seconds"],
        evidence_review_window_seconds=runtime_config["evidence_review_window_seconds"],
        ai_result_max_age_seconds=runtime_config["ai_result_max_age_seconds"],
    )
    elevator.last_calibration = ElevatorCalibration(
        mode="auto",
        completed_at=datetime.now(),
        sample_count=len(sample_frames),
        sample_target=30,
        duration_seconds=10.0,
        config=ElevatorConfigModel.from_dict(elevator.config.to_dict()),
        previous_config=ElevatorConfigModel.from_dict(previous_config),
    )
    elevator.last_calibration.confirm_door_baseline(
        config=elevator.config,
        door_roi=elevator.get_roi("door"),
    )
    try:
        await run_in_threadpool(service.update_elevator, elevator)
    except Exception as exc:
        diagnostics = service.get_monitor_diagnostics(elevator_id)
        diagnostics["last_error"] = "calibration_persist_failed"
        diagnostics["persist_error"] = str(exc)
        monitor_error(
            "calibration_persist_failed",
            "Calibration result save failed; please check backend logs and database health",
            diagnostics,
            500,
        )

    return {
        "message": "校准完成",
        "elevator_id": elevator_id,
        "config": elevator.config.to_dict(),
        "last_calibration": elevator.last_calibration.to_dict(),
    }


@router.post("/{elevator_id}/door-baseline/confirm", response_model=ElevatorResponse)
async def confirm_door_baseline(
    elevator_id: str,
    req: DoorBaselineConfirmRequest,
    request: Request,
    _: None = Depends(require_write_access),
):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="鏈嶅姟鏈垵濮嬪寲")

    elevator = service.get_elevator(elevator_id)
    if not elevator:
        raise HTTPException(status_code=404, detail="鐢垫涓嶅瓨鍦?")

    if elevator.last_calibration is None:
        raise HTTPException(status_code=400, detail="褰撳墠鐢垫杩樻病鏈夊彲纭鐨勯棬鐘舵€佸熀绾?")

    updated = await run_in_threadpool(lambda: service.confirm_door_baseline(elevator_id, note=req.note))
    if updated is None:
        raise HTTPException(status_code=404, detail="鐢垫涓嶅瓨鍦?")

    return {
        **updated.to_dict(),
        "is_online": service.is_monitor_running(elevator_id),
        "state": updated.state.value,
    }


@router.get("/{elevator_id}/recognition-profile")
async def get_recognition_profile(elevator_id: str, request: Request):
    service = get_elevator_service(request)
    elevator = service.get_elevator(elevator_id) if service else None
    if elevator is None:
        raise HTTPException(status_code=404, detail="elevator_not_found")
    profile = getattr(elevator, "recognition_profile", None)
    return profile.to_dict() if profile else {"status": "idle", "sample_count": 0, "quality": {}}


@router.post("/{elevator_id}/recognition-profile/recommend")
async def recommend_recognition_profile(
    elevator_id: str,
    request: Request,
    _: None = Depends(require_write_access),
):
    service = get_elevator_service(request)
    existing = service.get_elevator(elevator_id) if service else None
    if existing is None:
        raise HTTPException(status_code=404, detail="elevator_not_found")
    elevator = copy.deepcopy(existing)
    profile = RecognitionProfileService().recommend(elevator, _field_feedback_samples(request))
    elevator.recognition_profile = profile
    await run_in_threadpool(service.update_elevator, elevator)
    return profile.to_dict()


@router.post("/{elevator_id}/recognition-profile/apply")
async def apply_recognition_profile(
    elevator_id: str,
    request: Request,
    _: None = Depends(require_write_access),
):
    service = get_elevator_service(request)
    existing = service.get_elevator(elevator_id) if service else None
    if existing is None:
        raise HTTPException(status_code=404, detail="elevator_not_found")
    elevator = copy.deepcopy(existing)
    try:
        profile = RecognitionProfileService().apply(elevator)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    elevator.recognition_profile = profile
    await run_in_threadpool(service.update_elevator, elevator)
    return {"profile": profile.to_dict(), "config": elevator.config.to_dict()}


@router.post("/{elevator_id}/recognition-profile/rollback")
async def rollback_recognition_profile(
    elevator_id: str,
    request: Request,
    _: None = Depends(require_write_access),
):
    service = get_elevator_service(request)
    existing = service.get_elevator(elevator_id) if service else None
    if existing is None:
        raise HTTPException(status_code=404, detail="elevator_not_found")
    elevator = copy.deepcopy(existing)
    try:
        profile = RecognitionProfileService().rollback(elevator)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    elevator.recognition_profile = profile
    await run_in_threadpool(service.update_elevator, elevator)
    return {"profile": profile.to_dict(), "config": elevator.config.to_dict()}


@router.post("/start-all")
async def start_all_monitors(request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    await run_in_threadpool(service.start_all_monitors)
    return {"message": "所有监控已启动"}


@router.post("/stop-all")
async def stop_all_monitors(request: Request, _: None = Depends(require_write_access)):
    service = get_elevator_service(request)
    if not service:
        raise HTTPException(status_code=500, detail="服务未初始化")
    await run_in_threadpool(service.stop_all_monitors)
    return {"message": "所有监控已停止"}
