"""Autonomous AI configuration agent, multi-tier Auto-ROI, and turnkey elevator provisioning."""

from __future__ import annotations

import base64
import copy
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
import re
import time
from typing import Any, Optional

import cv2
import numpy as np

from ..api.config import persist_runtime_config, set_config
from ..models.alarm import AlarmStatus, AlarmType
from ..models.elevator import ElevatorConfig, ROIPosition
from ..runtime_context import get_runtime_optional
from .audit_service import read_audit_events
from .camera_discovery_service import discover_lan_cameras
from .mcp_server_service import redact_stream_url
from .storage_maintenance_service import StorageMaintenanceService


_DEFAULT_FRAME_WIDTH = 1280
_DEFAULT_FRAME_HEIGHT = 720
_MIN_ROI_PX = 20

_ROI_DEFAULT_LABELS = {
    "door": "AI门缝区",
    "detection": "AI人员检测区",
    "doorway": "AI门槛区",
    "floor_display": "AI楼层显示区",
    "mask": "AI屏蔽区",
    "motion": "AI运动区",
}

_SAFE_SYSTEM_CONFIG_FIELDS = {
    "alarm_cooldown",
    "enable_voice",
    "enable_push",
    "ai_vision_enabled",
    "ai_vision_confidence_threshold",
    "work_order_auto_reminder_enabled",
    "work_order_auto_reminder_interval_seconds",
}

_SAFE_STORAGE_POLICY_FIELDS = {
    "auto_cleanup_enabled",
    "evidence_retention_days",
    "log_retention_days",
    "backup_retention_count",
    "scheduled_backup_enabled",
    "backup_interval_hours",
}

_READ_ONLY_AGENT_TOOLS = {
    "get_system_overview",
    "list_elevators",
    "get_elevator_detail",
    "get_elevator_snapshot",
    "list_alarms",
    "list_work_orders",
    "get_storage_and_ops_status",
    "list_audit_events",
    "ai_analyze_alarm",
    "discover_lan_cameras",
    "list_assignees",
}

_ROI_PREVIEW_COLORS = {
    "door": (48, 198, 255),
    "detection": (80, 220, 120),
    "doorway": (40, 140, 255),
    "floor_display": (240, 180, 70),
    "mask": (140, 140, 160),
    "motion": (220, 110, 245),
}


def _strip_json_fence(text: str) -> str:
    cleaned = str(text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


def _extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = _strip_json_fence(text)
    if not cleaned:
        return None
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
        return None


def _clamp_roi(
    *,
    roi_type: str,
    x: int,
    y: int,
    width: int,
    height: int,
    frame_width: int,
    frame_height: int,
    name: str = "",
) -> ROIPosition:
    fw = max(64, int(frame_width))
    fh = max(64, int(frame_height))
    clamped_x = max(0, min(fw - _MIN_ROI_PX, int(round(x))))
    clamped_y = max(0, min(fh - _MIN_ROI_PX, int(round(y))))
    clamped_w = max(_MIN_ROI_PX, min(fw - clamped_x, int(round(width))))
    clamped_h = max(_MIN_ROI_PX, min(fh - clamped_y, int(round(height))))
    label = str(name or "").strip() or _ROI_DEFAULT_LABELS.get(roi_type, roi_type)
    return ROIPosition(
        x=clamped_x,
        y=clamped_y,
        width=clamped_w,
        height=clamped_h,
        type=roi_type,
        name=label,
        frame_width=fw,
        frame_height=fh,
    )


def _grab_single_rtsp_frame(rtsp_url: str, timeout_seconds: float = 3.0):
    url = str(rtsp_url or "").strip()
    if not url:
        return None
    cap = None
    try:
        cap = cv2.VideoCapture(url)
        if hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC"):
            cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, int(timeout_seconds * 1000))
        if hasattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC"):
            cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, int(timeout_seconds * 1000))
        if not cap.isOpened():
            return None
        ok, frame = cap.read()
        if ok and frame is not None and getattr(frame, "size", 0) > 0:
            return frame
    except Exception:
        return None
    finally:
        if cap is not None:
            try:
                cap.release()
            except Exception:
                pass
    return None


def _capture_elevator_frame(
    elevator_service,
    elevator,
    *,
    probe_rtsp_if_stopped: bool = False,
):
    monitor = elevator_service.get_monitor(elevator.id) if elevator_service else None
    if monitor is not None:
        try:
            frame = monitor.get_latest_frame(include_stale=True)
        except TypeError:
            frame = monitor.get_latest_frame()
        except Exception:
            frame = None
        if frame is not None and getattr(frame, "size", 0) > 0:
            return frame

    if probe_rtsp_if_stopped and getattr(elevator, "rtsp_url", ""):
        return _grab_single_rtsp_frame(elevator.rtsp_url)
    return None


def _encode_frame_jpeg_b64(frame: np.ndarray, *, max_width: int = 960) -> tuple[str | None, int, int, int, int]:
    h, w = frame.shape[:2]
    scaled = frame
    scaled_w, scaled_h = w, h
    if max_width > 0 and w > max_width:
        scaled_w = int(max_width)
        scaled_h = max(1, int(round(h * (max_width / float(w)))))
        scaled = cv2.resize(frame, (scaled_w, scaled_h), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", scaled, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        return None, w, h, scaled_w, scaled_h
    encoded = base64.b64encode(buf.tobytes()).decode("ascii")
    return encoded, w, h, scaled_w, scaled_h


def _encode_frame_data_url(frame: np.ndarray, *, max_width: int = 960) -> tuple[str, int, int] | tuple[None, int, int]:
    encoded, w, h, _, _ = _encode_frame_jpeg_b64(frame, max_width=max_width)
    if not encoded:
        return None, w, h
    return f"data:image/jpeg;base64,{encoded}", w, h


def _render_rois_overlay(frame: np.ndarray, rois: list[Any]) -> np.ndarray:
    canvas = frame.copy()
    fh, fw = canvas.shape[:2]
    for roi in rois:
        rtype = str(getattr(roi, "type", "") or (roi.get("type") if isinstance(roi, dict) else "roi") or "roi")
        rx = int(getattr(roi, "x", 0) if not isinstance(roi, dict) else roi.get("x", 0))
        ry = int(getattr(roi, "y", 0) if not isinstance(roi, dict) else roi.get("y", 0))
        rw = int(getattr(roi, "width", 0) if not isinstance(roi, dict) else roi.get("width", 0))
        rh = int(getattr(roi, "height", 0) if not isinstance(roi, dict) else roi.get("height", 0))
        rfw = int(getattr(roi, "frame_width", 0) if not isinstance(roi, dict) else roi.get("frame_width", 0)) or fw
        rfh = int(getattr(roi, "frame_height", 0) if not isinstance(roi, dict) else roi.get("frame_height", 0)) or fh

        sx = fw / float(max(1, rfw))
        sy = fh / float(max(1, rfh))
        x1 = max(0, min(fw - 1, int(round(rx * sx))))
        y1 = max(0, min(fh - 1, int(round(ry * sy))))
        x2 = max(x1 + 1, min(fw - 1, int(round((rx + rw) * sx))))
        y2 = max(y1 + 1, min(fh - 1, int(round((ry + rh) * sy))))

        color = _ROI_PREVIEW_COLORS.get(rtype, (60, 210, 255))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        cv2.putText(
            canvas,
            rtype,
            (x1 + 4, max(16, y1 + 16)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.5,
            color,
            1,
            cv2.LINE_AA,
        )
    return canvas


def capture_elevator_snapshot_payload(
    target: Any,
    elevator_id: str,
    *,
    probe_rtsp_if_stopped: bool = False,
    draw_current_rois: bool = False,
    max_width: int = 960,
) -> dict[str, Any]:
    """Capture live elevator camera frame + ROI coordinates for multimodal MCP inspection."""
    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    if not elevator_service:
        raise ValueError("elevator_service_unavailable")

    eid = str(elevator_id or "").strip()
    if not eid:
        raise ValueError("elevator_id_required")
    elevator = elevator_service.get_elevator(eid)
    if elevator is None:
        raise ValueError(f"elevator_not_found: {eid}")

    frame = _capture_elevator_frame(
        elevator_service,
        elevator,
        probe_rtsp_if_stopped=bool(probe_rtsp_if_stopped),
    )
    existing_rois = [asdict(item) for item in (elevator.rois or [])]
    if frame is None:
        return {
            "ok": True,
            "elevator_id": elevator.id,
            "elevator_name": elevator.name,
            "has_frame": False,
            "frame_size": {"width": _DEFAULT_FRAME_WIDTH, "height": _DEFAULT_FRAME_HEIGHT},
            "roi_count": len(existing_rois),
            "rois": existing_rois,
            "draw_current_rois": bool(draw_current_rois),
            "message": "no_live_frame_available",
        }

    rendered = _render_rois_overlay(frame, elevator.rois or []) if (draw_current_rois and elevator.rois) else frame
    bounded_max_w = max(320, min(1280, int(max_width or 960)))
    encoded, fw, fh, scaled_w, scaled_h = _encode_frame_jpeg_b64(rendered, max_width=bounded_max_w)
    payload: dict[str, Any] = {
        "ok": True,
        "elevator_id": elevator.id,
        "elevator_name": elevator.name,
        "has_frame": bool(encoded),
        "frame_size": {"width": fw, "height": fh},
        "preview_size": {"width": scaled_w, "height": scaled_h},
        "roi_count": len(existing_rois),
        "rois": existing_rois,
        "draw_current_rois": bool(draw_current_rois),
        "message": "ok" if encoded else "frame_encode_failed",
    }
    if encoded:
        payload["_mcp_images"] = [{"data": encoded, "mimeType": "image/jpeg"}]
    return payload


def _generate_rois_via_vision_llm(
    frame: np.ndarray,
    llm_service,
) -> tuple[list[ROIPosition], str]:
    if llm_service is None:
        return [], "llm_service_unavailable"
    cfg = llm_service.get_config(decrypt_secrets=False)
    if not cfg.get("enabled"):
        return [], "llm_disabled"
    if not str(cfg.get("vision_model") or "").strip():
        return [], "vision_model_not_configured"

    data_url, fw, fh = _encode_frame_data_url(frame)
    if not data_url:
        return [], "frame_encode_failed"

    prompt = (
        "你是电梯监控视频 ROI 自动标定专家。请识别画面中的关键区域并返回严格 JSON（不要加多余解释），"
        "所有坐标均采用 0~1000 归一化坐标（左上角为 x1,y1，右下角为 x2,y2）：\n"
        '{\n'
        '  "door": {"x1": int, "y1": int, "x2": int, "y2": int},\n'
        '  "detection": {"x1": int, "y1": int, "x2": int, "y2": int},\n'
        '  "doorway": {"x1": int, "y1": int, "x2": int, "y2": int},\n'
        '  "floor_display": {"x1": int, "y1": int, "x2": int, "y2": int} | null\n'
        '}\n'
        "其中 door 为轿厢门中缝/开关门区域，detection 为轿厢内部人员检测区域，doorway 为电梯门口门槛防夹/挡门区，floor_display 为楼层数字显示屏区域（无则填 null）。"
    )
    res = llm_service.chat_completion(
        [
            {"role": "system", "content": "只输出合法 JSON 对象。"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        use_vision_model=True,
        max_tokens=512,
        require_enabled=True,
    )
    if not res.get("ok"):
        return [], res.get("error_code") or "vision_llm_failed"

    parsed = _extract_json_object(res.get("content", ""))
    if not parsed:
        return [], "vision_llm_invalid_json"

    rois: list[ROIPosition] = []
    seen_door = False
    for roi_type in ("door", "detection", "doorway", "floor_display", "mask"):
        box = parsed.get(roi_type)
        if not isinstance(box, dict):
            continue
        if roi_type == "door" and seen_door:
            continue
        try:
            x1 = float(box["x1"]) / 1000.0 * fw
            y1 = float(box["y1"]) / 1000.0 * fh
            x2 = float(box["x2"]) / 1000.0 * fw
            y2 = float(box["y2"]) / 1000.0 * fh
        except (KeyError, TypeError, ValueError):
            continue
        left, right = min(x1, x2), max(x1, x2)
        top, bottom = min(y1, y2), max(y1, y2)
        if (right - left) < 12 or (bottom - top) < 12:
            continue
        rois.append(
            _clamp_roi(
                roi_type=roi_type,
                x=int(round(left)),
                y=int(round(top)),
                width=int(round(right - left)),
                height=int(round(bottom - top)),
                frame_width=fw,
                frame_height=fh,
            )
        )
        if roi_type == "door":
            seen_door = True

    if not any(item.type == "door" for item in rois):
        return [], "vision_llm_missing_door_roi"
    return rois, ""


def _generate_rois_via_opencv(frame: np.ndarray) -> list[ROIPosition]:
    fh, fw = frame.shape[:2]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    gray_blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Search central 20%..80% horizontally and 15%..90% vertically for the primary door seam.
    y_start = int(fh * 0.15)
    y_end = max(y_start + 10, int(fh * 0.90))
    x_start = int(fw * 0.20)
    x_end = max(x_start + 10, int(fw * 0.80))

    sobel_x = np.abs(cv2.Sobel(gray_blur[y_start:y_end, :], cv2.CV_64F, 1, 0, ksize=3))
    col_energy = sobel_x.mean(axis=0)
    best_x = x_start + int(np.argmax(col_energy[x_start:x_end]))

    door_w = max(_MIN_ROI_PX, int(round(fw * 0.14)))
    door_x = max(0, min(fw - door_w, best_x - door_w // 2))
    door_y = int(round(fh * 0.16))
    door_h = int(round(fh * 0.72))

    det_x = int(round(fw * 0.14))
    det_y = int(round(fh * 0.12))
    det_w = int(round(fw * 0.72))
    det_h = int(round(fh * 0.80))

    dw_w = max(_MIN_ROI_PX, int(round(fw * 0.36)))
    dw_x = max(0, min(fw - dw_w, best_x - dw_w // 2))
    dw_y = int(round(fh * 0.62))
    dw_h = int(round(fh * 0.30))

    return [
        _clamp_roi(roi_type="door", x=door_x, y=door_y, width=door_w, height=door_h, frame_width=fw, frame_height=fh),
        _clamp_roi(roi_type="detection", x=det_x, y=det_y, width=det_w, height=det_h, frame_width=fw, frame_height=fh),
        _clamp_roi(roi_type="doorway", x=dw_x, y=dw_y, width=dw_w, height=dw_h, frame_width=fw, frame_height=fh),
        _clamp_roi(
            roi_type="floor_display",
            x=int(round(fw * 0.70)),
            y=int(round(fh * 0.06)),
            width=int(round(fw * 0.20)),
            height=int(round(fh * 0.14)),
            frame_width=fw,
            frame_height=fh,
        ),
    ]


def _generate_offline_template_rois(fw: int = _DEFAULT_FRAME_WIDTH, fh: int = _DEFAULT_FRAME_HEIGHT) -> list[ROIPosition]:
    return [
        _clamp_roi(
            roi_type="door",
            x=int(round(fw * 0.43)),
            y=int(round(fh * 0.16)),
            width=int(round(fw * 0.14)),
            height=int(round(fh * 0.72)),
            frame_width=fw,
            frame_height=fh,
        ),
        _clamp_roi(
            roi_type="detection",
            x=int(round(fw * 0.15)),
            y=int(round(fh * 0.12)),
            width=int(round(fw * 0.70)),
            height=int(round(fh * 0.80)),
            frame_width=fw,
            frame_height=fh,
        ),
        _clamp_roi(
            roi_type="doorway",
            x=int(round(fw * 0.32)),
            y=int(round(fh * 0.62)),
            width=int(round(fw * 0.36)),
            height=int(round(fh * 0.30)),
            frame_width=fw,
            frame_height=fh,
        ),
    ]


def auto_draw_elevator_rois(
    target: Any,
    elevator_id: str,
    *,
    apply: bool = True,
    use_llm_vision: bool = True,
    probe_rtsp_if_stopped: bool = False,
    llm_service: Any = None,
) -> dict[str, Any]:
    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    if not elevator_service:
        raise ValueError("elevator_service_unavailable")

    existing = elevator_service.get_elevator(elevator_id)
    if existing is None:
        raise ValueError(f"elevator_not_found: {elevator_id}")

    elevator = copy.deepcopy(existing)
    previous_config = ElevatorConfig.from_dict(elevator.config.to_dict())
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

    frame = _capture_elevator_frame(
        elevator_service,
        elevator,
        probe_rtsp_if_stopped=probe_rtsp_if_stopped,
    )

    source = "template_offline"
    fallback_reason = ""
    rois: list[ROIPosition] = []
    if frame is not None:
        fh, fw = frame.shape[:2]
        if use_llm_vision and llm_service is not None:
            rois, fallback_reason = _generate_rois_via_vision_llm(frame, llm_service)
            if rois:
                source = "vision_llm"
        if not rois:
            rois = _generate_rois_via_opencv(frame)
            source = "opencv_seam_analysis"
    else:
        fw, fh = _DEFAULT_FRAME_WIDTH, _DEFAULT_FRAME_HEIGHT
        rois = _generate_offline_template_rois(fw, fh)
        fallback_reason = "no_live_frame_using_standard_template"

    if apply:
        elevator.rois = rois
        elevator_service.update_door_baseline_tracking(
            elevator,
            baseline_config=previous_config,
            baseline_door_roi=previous_door_roi,
        )
        elevator_service.update_elevator(elevator)

    return {
        "ok": True,
        "elevator_id": elevator.id,
        "elevator_name": elevator.name,
        "applied": bool(apply),
        "source": source,
        "needs_frame_recheck": source == "template_offline",
        "fallback_reason": fallback_reason,
        "frame_size": {"width": fw, "height": fh},
        "rois": [asdict(item) for item in rois],
    }


def _find_or_create_assignee(
    db_service,
    name: str,
    phone: str = "",
    notes: str = "",
) -> tuple[str, bool]:
    cleaned_name = str(name or "").strip()
    if not cleaned_name or db_service is None:
        return "", False
    for existing in db_service.get_assignees():
        if str(existing.name or "").strip().lower() == cleaned_name.lower():
            return existing.id, False
    created = db_service.create_assignee(
        name=cleaned_name,
        phone=str(phone or "").strip(),
        is_active=True,
        notes=str(notes or "").strip() or "AI 自动配置创建",
    )
    return created.id, True


def auto_provision_elevator(
    target: Any,
    *,
    name: str,
    rtsp_url: str = "",
    building: str = "",
    floor: str = "",
    location: str = "",
    camera_ip: str = "",
    camera_vendor: str = "",
    assignee_name: str = "",
    assignee_phone: str = "",
    assignee_id: str = "",
    auto_roi: bool = True,
    start_monitor: bool = True,
    door_block_time: Optional[int] = None,
    suspect_threshold: Optional[int] = None,
    update_if_exists: bool = True,
    llm_service: Any = None,
) -> dict[str, Any]:
    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    db_service = getattr(runtime, "db_service", None) if runtime else None
    if not elevator_service:
        raise ValueError("elevator_service_unavailable")

    cleaned_name = str(name or "").strip()
    if not cleaned_name:
        raise ValueError("elevator_name_required")

    app = getattr(target, "app", target)
    license_service = getattr(getattr(app, "state", None), "license_service", None)
    steps: list[dict[str, Any]] = []

    resolved_assignee_id = str(assignee_id or "").strip()
    if not resolved_assignee_id and assignee_name:
        resolved_assignee_id, created_assignee = _find_or_create_assignee(db_service, assignee_name, assignee_phone)
        steps.append(
            {
                "step": "assignee",
                "ok": bool(resolved_assignee_id),
                "detail": f"{'已创建' if created_assignee else '已关联'}责任人 {assignee_name}",
            }
        )

    matched = None
    if update_if_exists:
        for item in elevator_service.get_all_elevators():
            if str(item.name or "").strip().lower() == cleaned_name.lower():
                matched = copy.deepcopy(item)
                break

    if matched is None:
        elevator = elevator_service.create_elevator(
            name=cleaned_name,
            rtsp_url=str(rtsp_url or "").strip(),
            location=str(location or "").strip(),
            building=str(building or "").strip(),
            floor=str(floor or "").strip(),
            camera_ip=str(camera_ip or "").strip(),
            camera_vendor=str(camera_vendor or "").strip(),
            assignee_id=resolved_assignee_id,
            license_service=license_service,
        )
        steps.append({"step": "create_elevator", "ok": True, "detail": f"已创建电梯 {elevator.name} ({elevator.id})"})
    else:
        if rtsp_url:
            matched.rtsp_url = str(rtsp_url).strip()
        if location:
            matched.location = str(location).strip()
        if building:
            matched.building = str(building).strip()
        if floor:
            matched.floor = str(floor).strip()
        if camera_ip:
            matched.camera_ip = str(camera_ip).strip()
        if camera_vendor:
            matched.camera_vendor = str(camera_vendor).strip()
        if resolved_assignee_id:
            matched.assignee_id = resolved_assignee_id
        elevator_service.update_elevator(matched)
        elevator = matched
        steps.append({"step": "update_elevator", "ok": True, "detail": f"已更新现有电梯 {elevator.name} ({elevator.id})"})

    # Apply detection thresholds when supplied
    threshold_changed = False
    if door_block_time is not None:
        elevator.config.door_block_time = max(10, min(300, int(door_block_time)))
        threshold_changed = True
    if suspect_threshold is not None:
        elevator.config.suspect_threshold = max(15, min(300, int(suspect_threshold)))
        threshold_changed = True
    if threshold_changed:
        elevator_service.update_elevator(elevator)
        steps.append(
            {
                "step": "thresholds",
                "ok": True,
                "detail": f"挡门={elevator.config.door_block_time}s, 困人怀疑={elevator.config.suspect_threshold}s",
            }
        )

    monitor_running = False
    if start_monitor and str(elevator.rtsp_url or "").strip():
        try:
            monitor_running = bool(elevator_service.start_monitor(elevator.id))
            steps.append(
                {
                    "step": "start_monitor",
                    "ok": monitor_running,
                    "detail": "监控任务已启动" if monitor_running else "监控未能启动（请检查 RTSP 连通性）",
                }
            )
        except Exception as exc:
            steps.append({"step": "start_monitor", "ok": False, "detail": f"启动失败: {exc}"})

    roi_result = None
    if auto_roi:
        roi_result = auto_draw_elevator_rois(
            target,
            elevator.id,
            apply=True,
            use_llm_vision=True,
            probe_rtsp_if_stopped=False,
            llm_service=llm_service,
        )
        steps.append(
            {
                "step": "auto_roi",
                "ok": True,
                "detail": f"已自动标定 {len(roi_result['rois'])} 个 ROI（模式: {roi_result['source']}）",
            }
        )

    latest = elevator_service.get_elevator(elevator.id) or elevator
    return {
        "ok": True,
        "elevator_id": latest.id,
        "elevator_name": latest.name,
        "rtsp_url": redact_stream_url(latest.rtsp_url),
        "assignee_id": latest.assignee_id,
        "monitor_running": bool(monitor_running or elevator_service.is_monitor_running(latest.id)),
        "roi_source": roi_result.get("source") if roi_result else "",
        "rois": roi_result.get("rois") if roi_result else [asdict(r) for r in latest.rois],
        "steps": steps,
    }


def _serialize_elevator_brief(elevator_service, elev) -> dict[str, Any]:
    raw = elev.to_dict() if hasattr(elev, "to_dict") else {}
    cfg = raw.get("config") if isinstance(raw.get("config"), dict) else {}
    cal = raw.get("last_calibration") if isinstance(raw.get("last_calibration"), dict) else {}
    rois = raw.get("rois") if isinstance(raw.get("rois"), list) else [asdict(r) for r in (getattr(elev, "rois", None) or [])]
    eid = str(raw.get("id") or getattr(elev, "id", ""))
    running = False
    if elevator_service:
        try:
            running = bool(elevator_service.is_monitor_running(eid))
        except Exception:
            running = False
    return {
        "id": eid,
        "name": raw.get("name", getattr(elev, "name", "")),
        "building": raw.get("building", getattr(elev, "building", "")),
        "floor": raw.get("floor", getattr(elev, "floor", "")),
        "location": raw.get("location", getattr(elev, "location", "")),
        "state": raw.get("state", ""),
        "rtsp_url": redact_stream_url(raw.get("rtsp_url", getattr(elev, "rtsp_url", ""))),
        "assignee_id": raw.get("assignee_id", getattr(elev, "assignee_id", "")),
        "roi_count": len(rois),
        "rois": rois,
        "config": {
            "door_block_time": cfg.get("door_block_time"),
            "suspect_threshold": cfg.get("suspect_threshold"),
            "door_baseline_status": cal.get("door_baseline_status") or ("uncalibrated" if not cal else "verified"),
            "door_baseline_required": bool(cal.get("door_baseline_required", False)),
        },
        "monitor_running": running,
    }


def _serialize_alarm_brief(alarm) -> dict[str, Any]:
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


def _resolve_alarm_snapshot_for_agent(target: Any, alarm, *, include_snapshot: bool) -> Path | None:
    if not include_snapshot or not getattr(alarm, "images", None):
        return None
    raw_ref = str(alarm.images[0] or "").strip()
    if not raw_ref or "://" in raw_ref or raw_ref.lower().startswith("data:"):
        return None
    rel_path = Path(raw_ref)
    if rel_path.is_absolute():
        return None

    runtime = get_runtime_optional(target)
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    db_path = getattr(getattr(alarm_service, "db", None), "db_path", None)
    if db_path:
        runtime_root = Path(db_path).resolve(strict=False).parent.parent
        evidence_root = (runtime_root / "logs" / "alarms").resolve(strict=False)
        candidate = (runtime_root / rel_path).resolve(strict=False)
        try:
            candidate.relative_to(evidence_root)
            if candidate.is_file():
                return candidate
        except ValueError:
            pass

    fallback_root = getattr(runtime, "runtime_root", None) if runtime else None
    base_root = Path(fallback_root) if fallback_root else Path(__file__).resolve().parents[2]
    candidate = (base_root / rel_path).resolve(strict=False)
    return candidate if candidate.is_file() else None


def _check_mobile_case_lock_safe(target: Any, alarm_id: str) -> str | None:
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


def _storage_svc_for_agent(target: Any) -> StorageMaintenanceService:
    app = getattr(target, "app", target)
    state = getattr(app, "state", None)
    existing = getattr(state, "storage_maintenance_service", None) if state is not None else None
    if existing is not None:
        return existing
    runtime = get_runtime_optional(target)
    runtime_root = getattr(runtime, "runtime_root", None) if runtime else None
    base_root = Path(runtime_root) if runtime_root else Path(__file__).resolve().parents[2]
    db_path = getattr(getattr(runtime, "db_service", None), "db_path", None)
    config_path = getattr(runtime, "config_path", None)
    return StorageMaintenanceService(
        base_root,
        db_path=str(db_path) if db_path else None,
        config_path=config_path,
    )


def _agent_tool_schemas(*, allow_mutations: bool) -> list[dict[str, Any]]:
    read_tools = [
        {
            "type": "function",
            "function": {
                "name": "get_system_overview",
                "description": "获取平台全局运行概览、电梯总数、在线数、待处理告警数与磁盘健康度。",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_elevators",
                "description": "查询已接入的电梯列表及其位置、ROI 数量与坐标、阈值和监控状态（支持按项目/状态/关键词过滤）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string", "description": "项目/楼栋精确过滤"},
                        "status": {"type": "string", "description": "状态过滤（normal/alarm/offline/paused）"},
                        "keyword": {"type": "string", "description": "按编号/名称/位置模糊匹配"},
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_elevator_detail",
                "description": "获取单台电梯详情、ROI 坐标、门基线与监测诊断信息。",
                "parameters": {
                    "type": "object",
                    "properties": {"elevator_id": {"type": "string", "description": "电梯唯一 ID"}},
                    "required": ["elevator_id"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_elevator_snapshot",
                "description": "抓取指定电梯最新画面尺寸与当前 ROI 分布，必要时探测一次离线 RTSP 流。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "elevator_id": {"type": "string", "description": "电梯唯一 ID"},
                        "probe_rtsp_if_stopped": {"type": "boolean"},
                        "draw_current_rois": {"type": "boolean"},
                        "max_width": {"type": "integer"},
                    },
                    "required": ["elevator_id"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_alarms",
                "description": "按状态、告警类型、电梯 ID 或天数查询告警列表及周期统计数据。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "alarm_type": {"type": "string"},
                        "elevator_id": {"type": "string"},
                        "days": {"type": "integer"},
                        "limit": {"type": "integer"},
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_work_orders",
                "description": "按状态、电梯 ID 或是否超时筛选维保/救援工单。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "elevator_id": {"type": "string"},
                        "overdue_only": {"type": "boolean"},
                        "limit": {"type": "integer"},
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_storage_and_ops_status",
                "description": "查看磁盘占用、自动清理与热备份状态、License 及跨站点边端心跳概览。",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_audit_events",
                "description": "检索平台关键配置变更、告警处置与操作审计轨迹。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string"},
                        "query": {"type": "string"},
                        "limit": {"type": "integer"},
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "ai_analyze_alarm",
                "description": "调用平台视觉/文本大模型对指定告警及抓拍进行风险研判与处置建议。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "alarm_id": {"type": "string"},
                        "include_snapshot": {"type": "boolean"},
                    },
                    "required": ["alarm_id"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "discover_lan_cameras",
                "description": "扫描局域网 ONVIF 摄像机，返回发现的摄像机 IP、厂商与建议 RTSP 模板。",
                "parameters": {
                    "type": "object",
                    "properties": {"timeout_seconds": {"type": "number"}},
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_assignees",
                "description": "查询责任人档案列表，获取已有责任人 ID、姓名与联系电话。",
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        },
    ]
    if not allow_mutations:
        return read_tools

    write_tools = [
        {
            "type": "function",
            "function": {
                "name": "create_assignee",
                "description": "创建或复用责任人档案。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "责任人姓名"},
                        "phone": {"type": "string", "description": "手机号"},
                        "notes": {"type": "string"},
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "create_elevator",
                "description": "新增一台电梯接入并配置 RTSP 视频流、楼栋与位置信息。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "电梯名称"},
                        "rtsp_url": {"type": "string", "description": "RTSP 视频流地址"},
                        "building": {"type": "string", "description": "楼栋，如 1栋 / A栋"},
                        "floor": {"type": "string"},
                        "location": {"type": "string", "description": "安装位置"},
                        "camera_ip": {"type": "string"},
                        "camera_vendor": {"type": "string"},
                        "assignee_id": {"type": "string"},
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_elevator_config",
                "description": "更新已有电梯的坐标 ROI 列表、检测阈值（挡门时间/困人阈值）、名称、RTSP、楼栋位置或绑定责任人。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "elevator_id": {"type": "string"},
                        "name": {"type": "string"},
                        "rtsp_url": {"type": "string"},
                        "building": {"type": "string"},
                        "floor": {"type": "string"},
                        "location": {"type": "string"},
                        "camera_ip": {"type": "string"},
                        "camera_vendor": {"type": "string"},
                        "door_block_time": {"type": "integer"},
                        "suspect_threshold": {"type": "integer"},
                        "assignee_id": {"type": "string"},
                        "rois": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "type": {"type": "string"},
                                    "name": {"type": "string"},
                                    "x": {"type": "integer"},
                                    "y": {"type": "integer"},
                                    "width": {"type": "integer"},
                                    "height": {"type": "integer"},
                                    "frame_width": {"type": "integer"},
                                    "frame_height": {"type": "integer"},
                                },
                                "required": ["type", "x", "y", "width", "height"],
                            },
                        },
                    },
                    "required": ["elevator_id"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "auto_draw_elevator_rois",
                "description": "自动分析电梯实时画面或标准模板，自动生成并保存门缝区/检测区/门槛区等 ROI。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "elevator_id": {"type": "string"},
                        "apply": {"type": "boolean"},
                        "use_llm_vision": {"type": "boolean"},
                        "probe_rtsp_if_stopped": {"type": "boolean"},
                    },
                    "required": ["elevator_id"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "start_or_stop_monitor",
                "description": "启动或停止指定电梯的实时监测任务。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "elevator_id": {"type": "string"},
                        "action": {"type": "string", "enum": ["start", "stop"]},
                    },
                    "required": ["elevator_id", "action"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "handle_alarm",
                "description": "将告警标记为开始处置（start_handle）或已解决（resolve）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "alarm_id": {"type": "string"},
                        "action": {"type": "string", "enum": ["start_handle", "resolve"]},
                        "handler": {"type": "string"},
                        "note": {"type": "string"},
                    },
                    "required": ["alarm_id", "action"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "add_work_order_note",
                "description": "向未关闭的工单时间线追加处置记录备注。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "work_order_id": {"type": "string"},
                        "note": {"type": "string"},
                        "operator_name": {"type": "string"},
                    },
                    "required": ["work_order_id", "note"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "confirm_door_baseline",
                "description": "确认指定电梯的门状态基线（解除交付门禁阻塞项之一）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "elevator_id": {"type": "string"},
                        "note": {"type": "string"},
                    },
                    "required": ["elevator_id"],
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "update_system_settings",
                "description": "安全更新系统运行参数或存储清理保留策略（仅限告警冷却、语音推送、视觉复核、工单催办与保留/备份策略，不可修改鉴权令牌）。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "alarm_cooldown": {"type": "integer"},
                        "enable_voice": {"type": "boolean"},
                        "enable_push": {"type": "boolean"},
                        "ai_vision_enabled": {"type": "boolean"},
                        "ai_vision_confidence_threshold": {"type": "number"},
                        "work_order_auto_reminder_enabled": {"type": "boolean"},
                        "work_order_auto_reminder_interval_seconds": {"type": "integer"},
                        "auto_cleanup_enabled": {"type": "boolean"},
                        "evidence_retention_days": {"type": "integer"},
                        "log_retention_days": {"type": "integer"},
                        "backup_retention_count": {"type": "integer"},
                        "scheduled_backup_enabled": {"type": "boolean"},
                        "backup_interval_hours": {"type": "integer"},
                    },
                    "additionalProperties": False,
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "auto_provision_elevator",
                "description": "一站式全自动接入单台电梯：自动关联/创建责任人、新增或更新电梯、应用阈值、启动监控并自动绘制保存 ROI。",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "rtsp_url": {"type": "string"},
                        "building": {"type": "string"},
                        "floor": {"type": "string"},
                        "location": {"type": "string"},
                        "camera_ip": {"type": "string"},
                        "camera_vendor": {"type": "string"},
                        "assignee_name": {"type": "string"},
                        "assignee_phone": {"type": "string"},
                        "assignee_id": {"type": "string"},
                        "auto_roi": {"type": "boolean"},
                        "start_monitor": {"type": "boolean"},
                        "door_block_time": {"type": "integer"},
                        "suspect_threshold": {"type": "integer"},
                        "update_if_exists": {"type": "boolean"},
                    },
                    "required": ["name"],
                    "additionalProperties": False,
                },
            },
        },
    ]
    return [*read_tools, *write_tools]


def _execute_agent_tool(
    target: Any,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    allow_mutations: bool,
    llm_service: Any,
    request: Any = None,
) -> dict[str, Any]:
    if not allow_mutations and tool_name not in _READ_ONLY_AGENT_TOOLS:
        raise ValueError("write_tools_blocked_in_plan_mode")

    runtime = get_runtime_optional(target)
    elevator_service = getattr(runtime, "elevator_service", None) if runtime else None
    alarm_service = getattr(runtime, "alarm_service", None) if runtime else None
    work_order_service = getattr(elevator_service, "work_order_service", None) if elevator_service else None
    db_service = getattr(runtime, "db_service", None) if runtime else None
    system_config = getattr(runtime, "system_config", None) if runtime else None
    app = getattr(target, "app", target)

    if tool_name == "get_system_overview":
        elevators = elevator_service.get_all_elevators() if elevator_service else []
        running = sum(1 for e in elevators if elevator_service.is_monitor_running(e.id)) if elevator_service else 0
        pending = alarm_service.get_pending_alarms() if alarm_service else []
        return {
            "elevators_total": len(elevators),
            "monitors_running": running,
            "pending_alarms": len(pending),
        }

    if tool_name == "list_elevators":
        elevators = elevator_service.get_all_elevators() if elevator_service else []
        project_filter = str(arguments.get("project") or "").strip().lower()
        status_filter = str(arguments.get("status") or "").strip().lower()
        keyword = str(arguments.get("keyword") or "").strip().lower()
        items = []
        for e in elevators:
            serialized = _serialize_elevator_brief(elevator_service, e)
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
        if not elevator_service:
            raise ValueError("elevator_service_unavailable")
        eid = str(arguments.get("elevator_id") or "").strip()
        if not eid:
            raise ValueError("elevator_id_required")
        elev = elevator_service.get_elevator(eid)
        if elev is None:
            raise ValueError(f"elevator_not_found: {eid}")
        detail = _serialize_elevator_brief(elevator_service, elev)
        try:
            detail["diagnostics"] = elevator_service.get_monitor_diagnostics(eid)
        except Exception:
            detail["diagnostics"] = {}
        return detail

    if tool_name == "get_elevator_snapshot":
        return capture_elevator_snapshot_payload(
            target,
            str(arguments.get("elevator_id") or ""),
            probe_rtsp_if_stopped=bool(arguments.get("probe_rtsp_if_stopped", False)),
            draw_current_rois=bool(arguments.get("draw_current_rois", False)),
            max_width=int(arguments.get("max_width") or 960),
        )

    if tool_name == "list_alarms":
        if not alarm_service:
            return {"count": 0, "alarms": [], "stats": {}}
        status_val = str(arguments.get("status") or "").strip().lower()
        type_val = str(arguments.get("alarm_type") or "").strip().lower()
        eid = str(arguments.get("elevator_id") or "").strip() or None
        days = max(1, min(365, int(arguments.get("days") or 30)))
        limit = max(1, min(100, int(arguments.get("limit") or 20)))
        parsed_status = AlarmStatus(status_val) if status_val else None
        parsed_type = AlarmType(type_val) if type_val else None
        alarms = alarm_service.get_alarms(
            elevator_id=eid,
            status=parsed_status,
            alarm_type=parsed_type,
            limit=limit,
        )
        return {
            "count": len(alarms),
            "alarms": [_serialize_alarm_brief(a) for a in alarms],
            "stats": alarm_service.get_stats(days=days),
        }

    if tool_name == "list_work_orders":
        if not work_order_service:
            return {"count": 0, "work_orders": []}
        status_val = str(arguments.get("status") or "").strip() or None
        eid = str(arguments.get("elevator_id") or "").strip() or None
        overdue_only = bool(arguments.get("overdue_only", False))
        limit = max(1, min(100, int(arguments.get("limit") or 20)))
        orders = work_order_service.get_work_orders(limit=limit, elevator_id=eid, status=status_val)
        serialized = [work_order_service.serialize_work_order(wo) for wo in orders]
        if overdue_only:
            serialized = [item for item in serialized if item.get("is_overdue")]
        return {"count": len(serialized), "work_orders": serialized}

    if tool_name == "get_storage_and_ops_status":
        state = getattr(app, "state", None)
        fleet_svc = getattr(state, "fleet_ops_service", None)
        license_svc = getattr(state, "license_service", None)
        return {
            "storage": _storage_svc_for_agent(target).get_status(),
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
        snapshot_path = _resolve_alarm_snapshot_for_agent(target, alarm, include_snapshot=include_snapshot)
        if llm_service is None:
            raise ValueError("llm_service_unavailable")
        result = llm_service.analyze_alarm_snapshot(_serialize_alarm_brief(alarm), image_path=snapshot_path)
        if not result.get("ok"):
            raise ValueError(result.get("message") or result.get("error_code") or "ai_analysis_failed")
        return result

    if tool_name == "discover_lan_cameras":
        timeout = max(0.3, min(5.0, float(arguments.get("timeout_seconds") or 1.2)))
        cameras = discover_lan_cameras(timeout=timeout)
        return {"count": len(cameras), "cameras": cameras}

    if tool_name == "list_assignees":
        assignees = db_service.get_assignees() if db_service else []
        return {"count": len(assignees), "assignees": [a.to_dict() for a in assignees]}

    if tool_name == "create_assignee":
        if not db_service:
            raise ValueError("db_service_unavailable")
        assignee_id, created = _find_or_create_assignee(
            db_service,
            arguments.get("name", ""),
            arguments.get("phone", ""),
            arguments.get("notes", ""),
        )
        if not assignee_id:
            raise ValueError("assignee_name_required")
        item = db_service.get_assignee(assignee_id)
        return {"ok": True, "created": created, "assignee": item.to_dict() if item else {"id": assignee_id}}

    if tool_name == "create_elevator":
        if not elevator_service:
            raise ValueError("elevator_service_unavailable")
        license_service = getattr(getattr(app, "state", None), "license_service", None)
        elev = elevator_service.create_elevator(
            name=str(arguments.get("name") or "").strip(),
            rtsp_url=str(arguments.get("rtsp_url") or "").strip(),
            location=str(arguments.get("location") or "").strip(),
            building=str(arguments.get("building") or "").strip(),
            floor=str(arguments.get("floor") or "").strip(),
            camera_ip=str(arguments.get("camera_ip") or "").strip(),
            camera_vendor=str(arguments.get("camera_vendor") or "").strip(),
            assignee_id=str(arguments.get("assignee_id") or "").strip(),
            license_service=license_service,
        )
        return {
            "ok": True,
            "elevator": {
                "id": elev.id,
                "name": elev.name,
                "building": elev.building,
                "location": elev.location,
                "rtsp_url": redact_stream_url(elev.rtsp_url),
                "assignee_id": elev.assignee_id,
            },
        }

    if tool_name == "update_elevator_config":
        if not elevator_service:
            raise ValueError("elevator_service_unavailable")
        eid = str(arguments.get("elevator_id") or "").strip()
        existing = elevator_service.get_elevator(eid)
        if existing is None:
            raise ValueError(f"elevator_not_found: {eid}")
        elev = copy.deepcopy(existing)
        prev_cfg = ElevatorConfig.from_dict(elev.config.to_dict())
        prev_door = elev.get_roi("door")

        for text_field in ("name", "rtsp_url", "building", "floor", "location", "camera_ip", "camera_vendor"):
            if arguments.get(text_field) is not None:
                setattr(elev, text_field, str(arguments[text_field]).strip())
        if arguments.get("assignee_id") is not None:
            elev.assignee_id = str(arguments["assignee_id"]).strip()
        if arguments.get("door_block_time") is not None:
            elev.config.door_block_time = max(10, min(300, int(arguments["door_block_time"])))
        if arguments.get("suspect_threshold") is not None:
            elev.config.suspect_threshold = max(15, min(300, int(arguments["suspect_threshold"])))
        if isinstance(arguments.get("rois"), list):
            elev.rois = [
                _clamp_roi(
                    roi_type=str(r.get("type") or "door"),
                    x=int(r["x"]),
                    y=int(r["y"]),
                    width=int(r["width"]),
                    height=int(r["height"]),
                    frame_width=int(r.get("frame_width") or _DEFAULT_FRAME_WIDTH),
                    frame_height=int(r.get("frame_height") or _DEFAULT_FRAME_HEIGHT),
                    name=str(r.get("name") or ""),
                )
                for r in arguments["rois"]
                if isinstance(r, dict)
            ]
        elevator_service.update_door_baseline_tracking(
            elev,
            baseline_config=prev_cfg,
            baseline_door_roi=prev_door,
        )
        elevator_service.update_elevator(elev)
        return {
            "ok": True,
            "elevator_id": elev.id,
            "name": elev.name,
            "rtsp_url": redact_stream_url(elev.rtsp_url),
            "roi_count": len(elev.rois),
            "rois": [asdict(r) for r in elev.rois],
            "door_block_time": elev.config.door_block_time,
            "suspect_threshold": elev.config.suspect_threshold,
        }

    if tool_name == "auto_draw_elevator_rois":
        eid = str(arguments.get("elevator_id") or "").strip()
        return auto_draw_elevator_rois(
            target,
            eid,
            apply=bool(arguments.get("apply", True)),
            use_llm_vision=bool(arguments.get("use_llm_vision", True)),
            probe_rtsp_if_stopped=bool(arguments.get("probe_rtsp_if_stopped", False)),
            llm_service=llm_service,
        )

    if tool_name == "start_or_stop_monitor":
        if not elevator_service:
            raise ValueError("elevator_service_unavailable")
        eid = str(arguments.get("elevator_id") or "").strip()
        action = str(arguments.get("action") or "").strip().lower()
        if not eid or action not in {"start", "stop"}:
            raise ValueError("invalid_monitor_arguments")
        if not elevator_service.get_elevator(eid):
            raise ValueError(f"elevator_not_found: {eid}")
        ok = elevator_service.start_monitor(eid) if action == "start" else elevator_service.stop_monitor(eid)
        return {"ok": bool(ok), "elevator_id": eid, "action": action}

    if tool_name == "handle_alarm":
        alarm_id = str(arguments.get("alarm_id") or "").strip()
        action = str(arguments.get("action") or "").strip().lower()
        if not alarm_id or action not in {"start_handle", "resolve"}:
            raise ValueError("invalid_handle_alarm_arguments")
        lock_error = _check_mobile_case_lock_safe(target, alarm_id)
        if lock_error:
            raise ValueError(lock_error)
        if not alarm_service or not alarm_service.get_alarm(alarm_id):
            raise ValueError(f"alarm_not_found: {alarm_id}")
        handler = str(arguments.get("handler") or "AI_AGENT").strip()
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
        operator_name = str(arguments.get("operator_name") or "AI_AGENT").strip()
        if not work_order_service:
            raise ValueError("work_order_service_unavailable")
        wo = work_order_service.add_note(
            work_order_id,
            note=note,
            operator_name=operator_name,
        )
        return {"ok": True, "work_order": work_order_service.serialize_work_order(wo)}

    if tool_name == "confirm_door_baseline":
        if not elevator_service:
            raise ValueError("elevator_service_unavailable")
        eid = str(arguments.get("elevator_id") or "").strip()
        updated = elevator_service.confirm_door_baseline(eid, note=str(arguments.get("note") or "AI配置确认"))
        if updated is None:
            raise ValueError(f"elevator_not_found: {eid}")
        return {"ok": True, "elevator_id": eid}

    if tool_name == "update_system_settings":
        sys_cfg = getattr(runtime, "system_config", None) if runtime else None
        changed: list[str] = []
        if sys_cfg is not None:
            for field_name in _SAFE_SYSTEM_CONFIG_FIELDS:
                if field_name in arguments and arguments[field_name] is not None:
                    setattr(sys_cfg, field_name, arguments[field_name])
                    changed.append(field_name)
            if changed:
                sys_cfg.updated_at = datetime.now()
                cfg_path = persist_runtime_config(sys_cfg, request=request)
                set_config(sys_cfg, config_path=cfg_path)
                if elevator_service and hasattr(elevator_service, "apply_system_config_to_monitors"):
                    elevator_service.apply_system_config_to_monitors(sys_cfg)

        storage_svc = getattr(getattr(app, "state", None), "storage_maintenance_service", None)
        storage_updates = {
            key: arguments[key]
            for key in _SAFE_STORAGE_POLICY_FIELDS
            if key in arguments and arguments[key] is not None
        }
        if storage_svc is not None and storage_updates:
            storage_svc.update_policy(storage_updates)
            changed.extend(storage_updates.keys())

        return {"ok": True, "updated_fields": sorted(set(changed))}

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
            llm_service=llm_service,
        )

    raise ValueError(f"unknown_tool: {tool_name}")


def run_config_agent(
    target: Any,
    *,
    instruction: str,
    llm_service: Any,
    mode: str = "auto",
    history: list[dict[str, str]] | None = None,
    max_steps: int = 8,
    request: Any = None,
) -> dict[str, Any]:
    cleaned_instruction = str(instruction or "").strip()
    if not cleaned_instruction:
        return {
            "ok": False,
            "mode": mode,
            "reply": "",
            "model": "",
            "steps_executed": 0,
            "actions_taken": [],
            "error_code": "instruction_required",
            "message": "请输入配置指令或运维问题",
        }

    allow_mutations = str(mode or "auto").strip().lower() == "auto"
    tool_schemas = _agent_tool_schemas(allow_mutations=allow_mutations)

    system_msg = (
        "你是电梯安全监控系统的全自动配置与运维代理（AI Agent）。\n"
        f"当前运行模式：{'【全自动执行模式】可直接调用配置与运维工具新增电梯、绑定责任人、自动绘制或精调 ROI、确认门基线、修改安全阈值与系统存储参数、启停监控以及处置告警/工单，完成后清晰总结每一步结果。' if allow_mutations else '【只读规划模式】仅允许调用只读查询工具盘点现状（设备、ROI、告警、工单、存储与审计日志），严禁执行写操作，请向管理员列出完整配置方案。'}\n"
        "请严格依据工具返回的真实结果回复，不要编造未生成的 ID 或未执行的步骤。如果已有电梯需要画 ROI，优先调用 auto_draw_elevator_rois 或先用 get_elevator_snapshot 查看尺寸与现有 ROI 后调用 update_elevator_config；如果接入新电梯，优先调用 auto_provision_elevator 或依次调用 create_assignee / create_elevator / auto_draw_elevator_rois。"
    )

    messages: list[dict[str, Any]] = [{"role": "system", "content": system_msg}]
    for item in (history or [])[-6:]:
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"} and item.get("content"):
            messages.append({"role": item["role"], "content": str(item["content"])[:2000]})
    messages.append({"role": "user", "content": cleaned_instruction})

    actions_taken: list[dict[str, Any]] = []
    started_all = time.perf_counter()
    final_reply = ""
    last_model = ""

    for step_idx in range(1, max_steps + 1):
        res = llm_service.chat_completion(
            messages,
            tools=tool_schemas,
            tool_choice="auto",
            require_enabled=True,
        )
        # Fallback cleanly if upstream proxy rejects `tools` with HTTP 400
        if not res.get("ok") and res.get("error_code") == "http_400":
            res = llm_service.chat_completion(messages, require_enabled=True)

        if not res.get("ok"):
            return {
                "ok": False,
                "mode": "auto" if allow_mutations else "plan",
                "reply": "",
                "model": res.get("model") or last_model,
                "steps_executed": step_idx - 1,
                "actions_taken": actions_taken,
                "total_latency_ms": int((time.perf_counter() - started_all) * 1000),
                "error_code": res.get("error_code") or "llm_error",
                "message": res.get("message") or "大模型调用失败",
            }

        last_model = res.get("model") or last_model
        tool_calls = res.get("tool_calls") or []
        if not tool_calls:
            final_reply = str(res.get("content") or "").strip()
            break

        messages.append(
            {
                "role": "assistant",
                "content": res.get("content") or None,
                "tool_calls": [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {"name": tc["name"], "arguments": tc["raw_arguments"]},
                    }
                    for tc in tool_calls
                ],
            }
        )

        for tc in tool_calls:
            t_start = time.perf_counter()
            tool_name = tc["name"]
            args = tc.get("arguments") if isinstance(tc.get("arguments"), dict) else {}
            try:
                tool_out = _execute_agent_tool(
                    target,
                    tool_name,
                    args,
                    allow_mutations=allow_mutations,
                    llm_service=llm_service,
                    request=request,
                )
                ok_flag = True
                sanitized_out = (
                    {k: v for k, v in tool_out.items() if k != "_mcp_images"}
                    if isinstance(tool_out, dict)
                    else tool_out
                )
                summary_text = json.dumps(sanitized_out, ensure_ascii=False, default=str)[:260]
            except Exception as exc:
                ok_flag = False
                sanitized_out = {"ok": False, "error": str(exc)}
                summary_text = str(exc)[:200]

            duration_ms = int((time.perf_counter() - t_start) * 1000)
            safe_args = {
                k: (redact_stream_url(v) if k == "rtsp_url" else v)
                for k, v in args.items()
            }
            actions_taken.append(
                {
                    "step": step_idx,
                    "tool": tool_name,
                    "arguments": safe_args,
                    "ok": ok_flag,
                    "summary": summary_text,
                    "duration_ms": duration_ms,
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": json.dumps(sanitized_out, ensure_ascii=False, default=str),
                }
            )
    else:
        final_reply = "已完成最大轮次自动配置工具调用，请核对上方执行明细。"

    return {
        "ok": True,
        "mode": "auto" if allow_mutations else "plan",
        "reply": final_reply or "已完成自动配置任务。",
        "model": last_model,
        "steps_executed": len(actions_taken),
        "actions_taken": actions_taken,
        "total_latency_ms": int((time.perf_counter() - started_all) * 1000),
        "error_code": "",
        "message": "ok",
    }
