"""
Elevator service.

Manages elevator records, monitor lifecycles, alarm snapshots, and
operator-facing diagnostics guidance.
"""

import copy
from datetime import datetime, timedelta
import os
import queue
from pathlib import Path
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlsplit

import cv2
import numpy as np

from ..core.ai_vision_detector import AIVisionDetector
from ..core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from ..models.alarm import AlarmType
from ..models.elevator import Elevator, ElevatorStateEnum
from ..repositories.assignee_repository import AssigneeRepository
from ..repositories.elevator_repository import ElevatorRepository
from ..repositories.work_order_repository import WorkOrderRepository
from .alarm_evidence_service import AlarmEvidenceService
from .alarm_service import AlarmService
from .audit_service import append_audit_event
from .database import DatabaseService
from .monitor_diagnostics_service import MonitorDiagnosticsService
from .monitor_lifecycle_service import MonitorLifecycleService
from .live_preview_service import (
    LivePreviewManager,
    LivePreviewSettings,
    MonitorFramePreviewSource,
    normalize_live_preview_idle_timeout,
    normalize_live_preview_max_width,
    normalize_live_preview_quality,
    normalize_live_preview_target_fps,
)
from .rust_monitor_engine_adapter import RustMonitorEngineAdapter
from ..utils.rate_limited_log import RateLimitedPrinter
from .work_order_service import WorkOrderService
from .smoking_service import SmokingService


class ElevatorService:
    """Application service for elevator and monitor orchestration."""

    def __init__(
        self,
        db_service: DatabaseService,
        alarm_service: AlarmService,
        system_config=None,
        elevator_repository=None,
        assignee_repository=None,
        work_order_repository=None,
    ):
        self.db = db_service
        self.elevator_repository = elevator_repository or ElevatorRepository(db_service)
        self.assignee_repository = assignee_repository or AssigneeRepository(db_service)
        self.alarm_service = alarm_service
        self.system_config = system_config
        self.work_order_service = WorkOrderService(
            db_service,
            config=system_config,
            work_order_repository=work_order_repository or WorkOrderRepository(db_service),
        )

        self._monitors: Dict[str, ElevatorMonitor] = {}
        self._elevators_lock = threading.RLock()
        self._elevators: Dict[str, Elevator] = {}
        self._callbacks: Dict[str, List[Callable]] = {
            "on_state_change": [],
            "on_alarm": [],
            "on_notification": [],
            "on_stats": [],
        }
        self._latest_stats_cache: Dict[str, Dict] = {}
        self._monitor_status_cache: Dict[str, Dict] = {}
        self._alarm_post_queue_maxsize = 256
        self._alarm_post_queue: queue.Queue = queue.Queue(maxsize=self._alarm_post_queue_maxsize)
        self._alarm_media_retry_limit = 2
        self._event_video_spool_max_frames = 24
        self._event_video_spool_max_dimension = 960
        self._event_video_spool_retention_seconds = 7 * 24 * 3600
        self._event_video_spool_max_bytes = 2 * 1024 * 1024 * 1024
        self._media_resume_scan_interval_seconds = 5.0
        self._last_media_resume_scan_at = 0.0
        self._media_job_lock = threading.Lock()
        self._queued_media_alarm_ids: set[str] = set()
        self._alarm_post_worker_stop = threading.Event()
        self._alarm_post_worker: Optional[threading.Thread] = None
        self._runtime_log = RateLimitedPrinter()
        self.monitor_lifecycle = MonitorLifecycleService(self)
        self.monitor_diagnostics = MonitorDiagnosticsService(self)
        self.rust_monitor_engine = RustMonitorEngineAdapter.from_system_config(system_config)
        self.alarm_evidence = AlarmEvidenceService(self)
        self.live_preview_manager = LivePreviewManager()

        self._load_elevators()
        self._alarm_snapshot_root = Path(self.db.db_path).resolve().parent.parent / "logs" / "alarms"
        self._frozen_alarm_samples = {}
        self._frozen_alarm_lock = threading.Lock()
        self.smoking = SmokingService(self)

    def _record_monitor_audit(self, action: str, elevator: Optional[Elevator]):
        if elevator is None:
            return

        append_audit_event(
            self.system_config,
            request=None,
            action=action,
            resource_type="elevator",
            resource_id=elevator.id,
            resource_name=elevator.name,
            details={
                "location": elevator.location,
                "building": elevator.building,
                "floor": elevator.floor,
            },
        )

    def _load_elevators(self):
        for elevator in self.elevator_repository.list():
            self._elevators[elevator.id] = elevator

    def register_callback(self, event: str, callback: Callable):
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _emit(self, event: str, **kwargs):
        for callback in self._callbacks.get(event, []):
            try:
                callback(**kwargs)
            except Exception as exc:
                self._runtime_log.print(
                    f"service_callback:{event}",
                    f"Callback error: {exc}",
                    interval_seconds=30.0,
                )

    def create_elevator(
        self,
        name: str,
        rtsp_url: str,
        location: str = "",
        building: str = "",
        floor: str = "",
        camera_ip: str = "",
        camera_port: int = 554,
        camera_vendor: str = "",
        camera_model: str = "",
        has_audio: bool = True,
        assignee_id: str = "",
        license_service=None,
    ) -> Elevator:
        with self._elevators_lock:
            if license_service is not None:
                billable_count = sum(
                    1
                    for item in self._elevators.values()
                    if not str(getattr(item, "id", "")).startswith("office-simulation-")
                )
                quota = license_service.check_elevator_quota(billable_count)
                if not quota.get("allowed", True):
                    raise PermissionError(quota.get("reason", "license_elevator_quota_exceeded"))

            elevator = Elevator(
                id=str(uuid.uuid4()),
                name=name,
                rtsp_url=rtsp_url,
                location=location,
                building=building,
                floor=floor,
                camera_ip=camera_ip,
                camera_port=camera_port,
                camera_vendor=camera_vendor,
                camera_model=camera_model,
                has_audio=has_audio,
                assignee_id=assignee_id,
            )

            self.elevator_repository.save(elevator)
            self._elevators[elevator.id] = elevator
            return elevator

    def get_elevator(self, elevator_id: str) -> Optional[Elevator]:
        with self._elevators_lock:
            return self._elevators.get(elevator_id)

    def get_all_elevators(self) -> List[Elevator]:
        with self._elevators_lock:
            return list(self._elevators.values())

    def update_elevator(self, elevator: Elevator) -> bool:
        if getattr(self, 'smoking', None):
            self.smoking.invalidate(elevator.id, 'settings_changed')
        elevator.normalize_directory_fields()
        elevator.updated_at = datetime.now()
        self._stamp_roi_frame_shape(elevator)
        with self._elevators_lock:
            self.elevator_repository.save(elevator)
            self._elevators[elevator.id] = elevator
        self._apply_runtime_elevator_settings(elevator)
        return True

    def _get_monitor_frame_shape(self, elevator_id: str) -> Optional[Dict[str, int]]:
        monitor = self._monitors.get(elevator_id)
        if not monitor:
            return None

        get_frame_shape = getattr(monitor, "get_frame_shape", None)
        if callable(get_frame_shape):
            frame_shape = get_frame_shape()
            if frame_shape and frame_shape.get("height") and frame_shape.get("width"):
                return {
                    "height": int(frame_shape["height"]),
                    "width": int(frame_shape["width"]),
                }

        get_roi_health = getattr(monitor, "get_roi_health", None)
        if callable(get_roi_health):
            roi_health = get_roi_health()
            frame_shape = (roi_health or {}).get("frame_shape") or {}
            if frame_shape.get("height") and frame_shape.get("width"):
                return {
                    "height": int(frame_shape["height"]),
                    "width": int(frame_shape["width"]),
                }

        get_latest_frame = getattr(monitor, "get_latest_frame", None)
        if callable(get_latest_frame):
            try:
                frame = get_latest_frame(include_stale=True)
            except TypeError:
                frame = get_latest_frame()
            if frame is not None and getattr(frame, "shape", None) is not None:
                height, width = frame.shape[:2]
                return {"height": int(height), "width": int(width)}

        return None

    def _stamp_roi_frame_shape(self, elevator: Elevator) -> None:
        frame_shape = self._get_monitor_frame_shape(elevator.id)
        if not frame_shape:
            return

        target_width = int(frame_shape["width"])
        target_height = int(frame_shape["height"])
        for roi in elevator.rois:
            source_width = int(roi.frame_width or 0)
            source_height = int(roi.frame_height or 0)
            if (
                source_width > 0
                and source_height > 0
                and (source_width != target_width or source_height != target_height)
            ):
                roi.x = int(round(roi.x * target_width / source_width))
                roi.width = int(round(roi.width * target_width / source_width))
                roi.y = int(round(roi.y * target_height / source_height))
                roi.height = int(round(roi.height * target_height / source_height))

            roi.frame_width = target_width
            roi.frame_height = target_height

    def _apply_runtime_elevator_settings(self, elevator: Elevator) -> None:
        monitor = self._monitors.get(elevator.id)
        apply_settings = getattr(monitor, "apply_elevator_settings", None)
        if callable(apply_settings):
            apply_settings(elevator)

    @staticmethod
    def _door_roi_differs(current_roi, reference_roi) -> bool:
        if current_roi is None and reference_roi is None:
            return False
        if current_roi is None or reference_roi is None:
            return True

        return any(
            getattr(current_roi, field, None) != getattr(reference_roi, field, None)
            for field in ("x", "y", "width", "height", "type")
        )

    def update_door_baseline_tracking(
        self,
        elevator: Elevator,
        *,
        baseline_config=None,
        baseline_door_roi=None,
    ):
        calibration = getattr(elevator, "last_calibration", None)
        if calibration is None:
            return

        reference_config = (
            calibration.door_baseline_reference_config
            or baseline_config
            or calibration.config
        )
        reference_door_roi = calibration.door_baseline_reference_roi or baseline_door_roi

        calibration.ensure_door_baseline_reference(
            config=reference_config,
            door_roi=reference_door_roi,
        )

        pending_items: List[str] = []
        current_config = getattr(elevator, "config", None)
        if reference_config and current_config:
            if current_config.door_variance_threshold != reference_config.door_variance_threshold:
                pending_items.append("door_variance_threshold")
            if current_config.door_stable_time != reference_config.door_stable_time:
                pending_items.append("door_stable_time")

        if self._door_roi_differs(elevator.get_roi("door"), reference_door_roi):
            pending_items.append("door_roi")

        calibration.mark_door_baseline_pending(pending_items)

    def confirm_door_baseline(self, elevator_id: str, *, note: str = "") -> Optional[Elevator]:
        existing = self.get_elevator(elevator_id)
        if not existing:
            return None

        elevator = copy.deepcopy(existing)
        if elevator.last_calibration is None:
            return elevator

        elevator.last_calibration.confirm_door_baseline(
            config=elevator.config,
            door_roi=elevator.get_roi("door"),
            note=note,
        )
        self.update_elevator(elevator)
        return elevator

    def delete_elevator(self, elevator_id: str) -> bool:
        self.stop_monitor(elevator_id)
        self.live_preview_manager.stop_source(elevator_id)

        with self._elevators_lock:
            result = self.elevator_repository.delete(elevator_id)
            if result:
                self._elevators.pop(elevator_id, None)
        return result

    def start_monitor(self, elevator_id: str) -> bool:
        return self.monitor_lifecycle.start_monitor(elevator_id)

    def _start_monitor_impl(self, elevator_id: str) -> bool:
        elevator = self._elevators.get(elevator_id)
        if not elevator:
            return False

        if elevator_id in self._monitors:
            return True

        config = ElevatorConfig(
            elevator_id=elevator.id,
            elevator_name=elevator.name,
            rtsp_url=elevator.rtsp_url,
            camera_vendor=elevator.camera_vendor,
            camera_model=elevator.camera_model,
            suspect_threshold=elevator.config.suspect_threshold,
            tip_notification_time=elevator.config.tip_notification_time,
            door_block_time=elevator.config.door_block_time,
            door_stable_time=elevator.config.door_stable_time,
            door_variance_threshold=elevator.config.door_variance_threshold,
            flow_threshold=elevator.config.flow_threshold,
            floor_display_stable_stop_seconds=getattr(
                elevator.config,
                "floor_display_stable_stop_seconds",
                2.0,
            ),
            door_consecutive_frames=elevator.config.consecutive_frames,
            door_cycle_window_seconds=getattr(elevator.config, "door_cycle_window_seconds", 120),
            door_cycle_count_threshold=getattr(elevator.config, "door_cycle_count_threshold", 3),
            door_cycle_cooldown=getattr(elevator.config, "door_cycle_cooldown", 120),
            motion_region_min_active_count=getattr(elevator.config, "motion_region_min_active_count", 1),
            evidence_short_window_seconds=getattr(elevator.config, "evidence_short_window_seconds", 3.0),
            evidence_review_window_seconds=getattr(elevator.config, "evidence_review_window_seconds", 8.0),
            ai_result_max_age_seconds=getattr(elevator.config, "ai_result_max_age_seconds", 3.0),
            ai_vision_enabled=bool(getattr(self.system_config, "ai_vision_enabled", False)),
            ai_vision_backend=str(getattr(self.system_config, "ai_vision_backend", "opencv_dnn_onnx") or "opencv_dnn_onnx"),
            ai_vision_model_path=str(getattr(self.system_config, "ai_vision_model_path", "") or ""),
            ai_vision_input_size=int(getattr(self.system_config, "ai_vision_input_size", 640) or 640),
            ai_vision_confidence_threshold=float(
                getattr(self.system_config, "ai_vision_confidence_threshold", 0.35) or 0.35
            ),
            ai_vision_nms_threshold=float(getattr(self.system_config, "ai_vision_nms_threshold", 0.45) or 0.45),
            ai_vision_min_interval_seconds=float(
                getattr(self.system_config, "ai_vision_min_interval_seconds", 1.0) or 1.0
            ),
            ai_vision_trigger_mode=str(getattr(self.system_config, "ai_vision_trigger_mode", "candidate") or "candidate"),
            ai_vision_person_confirm_threshold=float(
                getattr(self.system_config, "ai_vision_person_confirm_threshold", 0.55) or 0.55
            ),
            ai_vision_dnn_engine=str(getattr(self.system_config, "ai_vision_dnn_engine", "auto") or "auto"),
            ai_vision_runtime=str(getattr(self.system_config, "ai_vision_runtime", "") or ""),
            ai_vision_pool_size=int(getattr(self.system_config, "ai_vision_pool_size", 0) or 0),
        )

        monitor = ElevatorMonitor(config)

        for roi in elevator.rois:
            if roi.type == "door":
                monitor.set_door_roi(roi.x, roi.y, roi.width, roi.height)
            elif roi.type == "mask":
                monitor.add_mask_roi(roi.x, roi.y, roi.width, roi.height, roi.name)
            elif roi.type == "detection":
                monitor.set_detection_roi(roi.x, roi.y, roi.width, roi.height)
            elif roi.type == "floor_display":
                monitor.set_floor_display_roi(roi.x, roi.y, roi.width, roi.height)
            elif roi.type == "motion":
                monitor.add_motion_roi(roi.x, roi.y, roi.width, roi.height, roi.name)
            elif roi.type == "doorway":
                monitor.set_doorway_roi(roi.x, roi.y, roi.width, roi.height)

        monitor.register_callback("on_state_change", self._handle_state_change)
        monitor.register_callback("on_alarm", self._handle_alarm)
        monitor.register_callback("on_door_block", self._handle_door_block)
        monitor.register_callback("on_door_cycle", self._handle_door_cycle)
        monitor.register_callback("on_notification", self._handle_notification)
        monitor.register_callback('on_frame',
            lambda frame, stats, identifier=elevator.id: self.smoking.offer(identifier, frame, stats))
        monitor.register_callback(
            "on_stats",
            lambda stats, elevator_id=elevator.id: self._handle_monitor_stats(elevator_id, stats),
        )

        if not monitor.connect():
            try:
                failure_diagnostics = monitor.get_diagnostics()
            except Exception:
                failure_diagnostics = {}
            disconnect = getattr(monitor, "disconnect", None)
            if callable(disconnect):
                try:
                    disconnect()
                except Exception as exc:
                    self._runtime_log.print(
                        f"{elevator_id}:failed_monitor_cleanup",
                        f"failed monitor cleanup error: {exc}",
                        interval_seconds=30.0,
                    )
            self._update_monitor_status_cache(
                elevator_id,
                {
                    "is_running": False,
                    "effective_online": False,
                    "stream_state": "start_failed",
                    "latest_frame_available": False,
                    "last_frame_at": failure_diagnostics.get("last_frame_at"),
                    "last_frame_age_seconds": failure_diagnostics.get("last_frame_age_seconds"),
                    "last_error": failure_diagnostics.get("last_error") or "rtsp_connect_failed",
                    "read_failures": failure_diagnostics.get("read_failures", 0) or 0,
                    "first_frame_received": bool(failure_diagnostics.get("first_frame_received", False)),
                    "reconnect_attempts": failure_diagnostics.get("reconnect_attempts", 0) or 0,
                    "fps": 0,
                },
            )
            return False

        monitor.start()
        self._monitors[elevator_id] = monitor
        self.live_preview_manager.stop_source(elevator_id)
        self.resume_pending_alarm_media(elevator_id=elevator_id)
        self._update_monitor_status_cache(
            elevator_id,
            {
                "is_running": True,
                "effective_online": False,
                "stream_state": "starting",
                "latest_frame_available": False,
                "fps": 0,
            },
        )

        elevator.update_state(ElevatorStateEnum.ONLINE)
        self.elevator_repository.update_state(elevator_id, ElevatorStateEnum.ONLINE)
        self._record_monitor_audit("monitor.start", elevator)
        return True

    def apply_system_config_to_monitors(self, system_config=None) -> None:
        if system_config is not None:
            self.system_config = system_config
            self.work_order_service.config = system_config

        for monitor in list(self._monitors.values()):
            apply_system_settings = getattr(monitor, "apply_system_settings", None)
            if callable(apply_system_settings):
                apply_system_settings(self.system_config)

    def stop_monitor(self, elevator_id: str) -> bool:
        return self.monitor_lifecycle.stop_monitor(elevator_id)

    def _stop_monitor_impl(self, elevator_id: str) -> bool:
        self.smoking.invalidate(elevator_id)
        monitor = self._monitors.get(elevator_id)
        if not monitor:
            return True

        monitor.stop()
        monitor.disconnect()
        del self._monitors[elevator_id]
        self._update_monitor_status_cache(
            elevator_id,
            {
                "is_running": False,
                "effective_online": False,
                "stream_state": "stopped",
                "latest_frame_available": False,
                "fps": 0,
            },
        )

        elevator = self._elevators.get(elevator_id)
        if elevator:
            elevator.update_state(ElevatorStateEnum.OFFLINE)
            self.elevator_repository.update_state(elevator_id, ElevatorStateEnum.OFFLINE)
            self._record_monitor_audit("monitor.stop", elevator)

        return True

    def restart_monitor(self, elevator_id: str) -> bool:
        return self.monitor_lifecycle.restart_monitor(elevator_id)

    def _restart_monitor_impl(self, elevator_id: str) -> bool:
        self.stop_monitor(elevator_id)
        return self.start_monitor(elevator_id)

    def get_monitor(self, elevator_id: str) -> Optional[ElevatorMonitor]:
        return self.monitor_lifecycle.get_monitor(elevator_id)

    def _build_live_preview_settings(
        self,
        *,
        target_fps=None,
        max_width=None,
        quality=None,
    ) -> LivePreviewSettings:
        config = self.system_config
        return LivePreviewSettings.build(
            target_fps=(
                target_fps
                if target_fps is not None
                else getattr(config, "live_preview_target_fps", 45)
            ),
            max_width=(
                max_width
                if max_width is not None
                else getattr(config, "live_preview_max_width", 1280)
            ),
            quality=(
                quality
                if quality is not None
                else getattr(config, "live_preview_quality", 70)
            ),
            idle_timeout_seconds=normalize_live_preview_idle_timeout(
                getattr(config, "live_preview_idle_timeout_seconds", 15)
            ),
            capture_buffer_size=getattr(config, "stream_buffer_size", 1),
        )

    def get_live_preview_source(
        self,
        elevator_id: str,
        *,
        target_fps=None,
        max_width=None,
        quality=None,
    ):
        if getattr(self.system_config, "live_preview_enabled", True) is False:
            return None

        elevator = self._elevators.get(elevator_id)
        if not elevator:
            return None

        stream_url = str(getattr(elevator, "rtsp_url", "") or "").strip()
        if not stream_url:
            return None

        settings = self._build_live_preview_settings(
            target_fps=normalize_live_preview_target_fps(target_fps)
            if target_fps is not None
            else None,
            max_width=normalize_live_preview_max_width(max_width)
            if max_width is not None
            else None,
            quality=normalize_live_preview_quality(quality)
            if quality is not None
            else None,
        )
        monitor = self._monitors.get(elevator_id)
        if (
            monitor is not None
            and monitor.is_running()
            and callable(getattr(monitor, "wait_for_preview_frame", None))
        ):
            return MonitorFramePreviewSource(monitor, settings), settings
        source = self.live_preview_manager.get_source(elevator.id, stream_url, settings)
        return source, settings

    def _infer_stream_vendor_hint(self, elevator: Optional[Elevator], stream_url: str) -> str:
        explicit_vendor = str(getattr(elevator, "camera_vendor", "") or "").strip().lower()
        if explicit_vendor:
            return explicit_vendor

        normalized = str(stream_url or "").strip().lower()
        if normalized.startswith("ezopen://") or "ys7" in normalized or "ezviz" in normalized:
            return "ezviz"
        if "/streaming/channels/" in normalized or "hikvision" in normalized:
            return "hikvision"
        if "/cam/realmonitor" in normalized or "dahua" in normalized:
            return "dahua"
        return "unknown"

    def _build_stream_self_check(self, elevator: Optional[Elevator]) -> Dict[str, object]:
        stream_url = str(getattr(elevator, "rtsp_url", "") or "").strip()
        vendor_hint = self._infer_stream_vendor_hint(elevator, stream_url)

        if not stream_url:
            return {
                "stream_url_scheme": "",
                "stream_url_kind": "missing",
                "stream_vendor_hint": vendor_hint,
                "stream_runtime_support": False,
                "stream_self_check_summary": "未填写视频流地址",
            }

        scheme = urlsplit(stream_url).scheme.lower()
        if scheme == "rtsp":
            summary = "已填写 rtsp:// 地址；若仍打不开，请优先在同机用 VLC 验证"
            if vendor_hint == "ezviz":
                summary = "已填写 rtsp:// 地址；若仍打不开，不一定是地址写错"

            return {
                "stream_url_scheme": scheme,
                "stream_url_kind": "direct_rtsp",
                "stream_vendor_hint": vendor_hint,
                "stream_runtime_support": True,
                "stream_self_check_summary": summary,
            }

        stream_kind = "vendor_cloud" if scheme == "ezopen" else "unsupported_scheme"
        return {
            "stream_url_scheme": scheme,
            "stream_url_kind": stream_kind,
            "stream_vendor_hint": vendor_hint,
            "stream_runtime_support": False,
            "stream_self_check_summary": "当前地址不是系统可直连的视频流",
        }

    def _build_unsupported_stream_actions(self, diagnostics: Dict) -> List[str]:
        scheme = str(diagnostics.get("stream_url_scheme") or "").strip().lower()
        vendor_hint = str(diagnostics.get("stream_vendor_hint") or "unknown").strip().lower()

        actions: List[str] = []
        if scheme:
            actions.append(
                f"当前地址使用 {scheme}:// 协议，本系统当前仅支持 OpenCV 直连可打开的 rtsp:// 视频流"
            )
        else:
            actions.append("当前地址缺少可识别协议，请优先改为可直连 rtsp:// 地址")

        if scheme == "ezopen" or vendor_hint == "ezviz":
            actions.append("如为萤石云 ezopen:// 地址，不能直接用于当前监控；需改为设备本地 rtsp:// 地址或接入厂商视频 SDK")
            actions.append("不要再把该问题单纯判断为“RTSP 地址写错”；请先确认设备是否真的开放本地 RTSP")
            return actions

        actions.append("先用同一台电脑上的 VLC 验证该地址是否可播放")
        actions.append("若厂商工具可播而系统仍失败，再继续排查当前 OpenCV/FFmpeg 兼容性")
        return actions

    def get_monitor_diagnostics(self, elevator_id: str) -> Dict:
        return self.monitor_diagnostics.get_monitor_diagnostics(elevator_id)

    def _get_monitor_diagnostics_impl(self, elevator_id: str) -> Dict:
        elevator = self._elevators.get(elevator_id)
        monitor = self._monitors.get(elevator_id)

        diagnostics = {
            "elevator_id": elevator_id,
            "elevator_exists": elevator is not None,
            "monitor_present": monitor is not None,
            "is_running": monitor.is_running() if monitor else False,
            "rtsp_url": elevator.rtsp_url if elevator else None,
            "elevator_state": elevator.state.value if elevator else None,
            "latest_frame_available": False,
            "last_frame_at": None,
            "last_frame_age_seconds": None,
            "last_error": None,
            "read_failures": 0,
            "fps": 0,
            "stream_state": "disconnected",
            "first_frame_received": False,
            "reconnect_attempts": 0,
            "frozen_frame_suspected": False,
            "frame_repeat_count": 0,
            "frame_repeat_seconds": 0.0,
            "frame_signature_changed_at": None,
            "effective_online": False,
            "rust_engine": self._build_rust_engine_status(),
        }

        diagnostics.update(self._build_stream_self_check(elevator))

        if monitor:
            diagnostics.update(monitor.get_diagnostics())
        else:
            cached_status = copy.deepcopy(self._monitor_status_cache.get(elevator_id) or {})
            for key in (
                "stream_state",
                "latest_frame_available",
                "last_frame_at",
                "last_frame_age_seconds",
                "last_error",
                "read_failures",
                "fps",
                "first_frame_received",
                "reconnect_attempts",
                "frozen_frame_suspected",
                "frame_repeat_count",
                "frame_repeat_seconds",
                "frame_signature_changed_at",
                "effective_online",
            ):
                if key in cached_status:
                    diagnostics[key] = cached_status[key]
            diagnostics["monitor_present"] = False
            diagnostics["is_running"] = False

        diagnostics = self._attach_diagnostics_guidance(diagnostics)

        if monitor:
            self._cache_monitor_diagnostics(elevator_id, diagnostics)

        return diagnostics

    def _build_rust_engine_status(self) -> Dict:
        try:
            return self.rust_monitor_engine.self_check()
        except Exception as exc:
            return {
                "available": False,
                "health_label": "异常",
                "summary": "Rust 监控引擎诊断异常",
                "detail": str(exc),
                "snapshot": None,
                "suggested_actions": [
                    "检查 Rust 引擎路径配置和后端运行日志",
                    "如不需要 Rust 加速，可继续使用当前 Python 监控链路",
                ],
            }

    def _attach_diagnostics_guidance(self, diagnostics: Dict) -> Dict:
        if not diagnostics.get("elevator_exists"):
            diagnostics["summary"] = "电梯不存在"
            diagnostics["suggested_actions"] = [
                "确认电梯 ID 是否正确，建议从列表页重新进入详情页",
                "确认该电梯未被删除或停用",
            ]
            return diagnostics

        if not diagnostics.get("monitor_present") and not diagnostics.get("last_error"):
            if diagnostics.get("rtsp_url") and diagnostics.get("stream_runtime_support") is False:
                diagnostics["summary"] = str(
                    diagnostics.get("stream_self_check_summary") or "当前地址不是系统可直连的视频流"
                )
                diagnostics["suggested_actions"] = self._build_unsupported_stream_actions(diagnostics)
                return diagnostics
            diagnostics["summary"] = "监控尚未启动"
            diagnostics["suggested_actions"] = [
                "先在详情页启动监控",
                "检查 RTSP 地址是否已保存",
                "如启动失败，重新查看 diagnostics 返回的 last_error",
            ]
            return diagnostics

        last_error = diagnostics.get("last_error")
        latest_frame_available = diagnostics.get("latest_frame_available")
        is_running = diagnostics.get("is_running")
        stream_state = diagnostics.get("stream_state")
        frozen_frame_suspected = bool(
            diagnostics.get("frozen_frame_suspected") or stream_state == "frozen_suspected"
        )

        if stream_state == "waiting_for_frame":
            diagnostics["summary"] = "视频已连接，正在等待首帧"
            diagnostics["suggested_actions"] = [
                "等待 3 到 5 秒后再次刷新诊断，确认首帧是否已经到达",
                "持续观察 last_error 和 read_failures，判断是启动预热还是实际掉帧",
            ]
            return diagnostics

        if stream_state == "reconnecting":
            diagnostics["summary"] = "视频流正在自动重连"
            diagnostics["suggested_actions"] = [
                "先观察 reconnect_attempts 是否持续增长，确认系统是否正在自动恢复",
                "如果多次重连后仍无画面，优先检查摄像头供电、网络链路和 RTSP 码流配置",
            ]
            return diagnostics

        if stream_state == "stale":
            diagnostics["summary"] = "缓存画面已过期，实时流可能卡住"
            diagnostics["suggested_actions"] = [
                "检查摄像头是否仍在输出实时视频，确认当前页面不是旧缓存画面",
                "如果画面长期不更新，建议刷新诊断并结合 reconnect_attempts 判断是否需要重启监控",
            ]
            return diagnostics

        if frozen_frame_suspected:
            diagnostics["summary"] = "实时画面疑似卡帧，连接仍在但画面长时间未变化"
            diagnostics["suggested_actions"] = [
                "先观察现场是否有明显动作，再点击“刷新诊断”确认重复帧时长是否继续增长",
                "对比摄像头厂商客户端或 NVR 画面，确认是摄像头输出冻结还是当前系统取流链路卡住",
                "如果重复帧持续 20 秒以上仍不恢复，建议重启该路监控并留存 diagnostics 与现场截图",
            ]
            return diagnostics

        if last_error == "rtsp_url_missing":
            diagnostics["summary"] = "缺少 RTSP 地址"
            diagnostics["suggested_actions"] = [
                "补充或修正电梯 RTSP 地址后重新启动监控",
                "确认电梯详情页保存后的 RTSP 地址已经生效",
            ]
            return diagnostics

        if last_error == "rtsp_connect_failed":
            if diagnostics.get("stream_runtime_support") is False:
                diagnostics["summary"] = str(
                    diagnostics.get("stream_self_check_summary") or "当前地址不是系统可直连的视频流"
                )
                diagnostics["suggested_actions"] = self._build_unsupported_stream_actions(diagnostics)
                return diagnostics

            if diagnostics.get("stream_vendor_hint") == "ezviz":
                diagnostics["summary"] = "RTSP 视频流打开失败"
                diagnostics["suggested_actions"] = [
                    "先用同一台电脑上的 VLC 验证该 rtsp:// 地址是否能播放",
                    "若 VLC 也失败，优先排查萤石设备是否真的开放本地 RTSP、用户名密码、通道号和固件限制",
                    "若 VLC 能播而系统失败，问题更可能在当前 OpenCV/FFmpeg 兼容性，而不一定是地址写错",
                ]
                return diagnostics
            diagnostics["summary"] = "RTSP 连接失败"
            diagnostics["suggested_actions"] = [
                "确认 RTSP 地址、账号密码和通道号是否正确",
                "确认现场网络、防火墙或交换机策略允许访问摄像头",
                "先用 VLC 或厂家工具验证该 RTSP 地址是否可播放",
            ]
            return diagnostics

        if isinstance(last_error, str) and last_error.startswith("rtsp_connect_exception"):
            diagnostics["summary"] = "RTSP 连接异常"
            diagnostics["suggested_actions"] = [
                "检查摄像头是否在线以及网络是否稳定",
                "检查 RTSP 地址格式、鉴权方式和端口配置",
                "记录异常详情并保留现场日志与 diagnostics 输出",
            ]
            return diagnostics

        if last_error == "capture_not_open":
            diagnostics["summary"] = "视频流未打开"
            diagnostics["suggested_actions"] = [
                "重新启动监控并观察是否能成功建立视频流",
                "确认摄像头码流格式与当前运行环境兼容",
            ]
            return diagnostics

        if last_error == "frame_read_failed":
            diagnostics["summary"] = "已连接但无法读取视频帧"
            diagnostics["suggested_actions"] = [
                "检查摄像头主码流或子码流是否过高或不兼容",
                "确认现场网络抖动不会导致持续掉帧",
                "优先尝试降低分辨率、码率，或切换到更稳定的子码流",
            ]
            return diagnostics

        if is_running and not latest_frame_available:
            diagnostics["summary"] = "监控已启动但暂无可用画面"
            diagnostics["suggested_actions"] = [
                "等待几秒后重新抓拍，确认首帧是否到达",
                "检查 read_failures 是否持续增加",
                "如果仍无画面，建议停止后重新启动监控",
            ]
            return diagnostics

        if latest_frame_available:
            diagnostics["summary"] = "监控运行正常"
            diagnostics["suggested_actions"] = [
                "可继续执行抓拍、ROI 标定和自动校准",
                "建议同步留存截图和 smoke 报告用于现场验收",
            ]
            return diagnostics

        diagnostics["summary"] = "监控状态待进一步确认"
        diagnostics["suggested_actions"] = [
            "检查 last_error、read_failures 和 fps 字段",
            "保留 diagnostics 输出并结合现场截图继续排查",
        ]
        return diagnostics

    def _update_monitor_status_cache(self, elevator_id: str, values: Dict) -> Dict:
        cached = copy.deepcopy(self._monitor_status_cache.get(elevator_id) or {})
        cached.update(copy.deepcopy(values or {}))
        cached["updated_at"] = datetime.now()
        self._monitor_status_cache[elevator_id] = cached
        return cached

    def _extract_stats_fps(self, stats: Optional[Dict]) -> Optional[float]:
        if not isinstance(stats, dict):
            return None

        candidates = [
            stats.get("fps"),
            (stats.get("state") or {}).get("fps") if isinstance(stats.get("state"), dict) else None,
            (stats.get("stream") or {}).get("fps") if isinstance(stats.get("stream"), dict) else None,
        ]
        for candidate in candidates:
            if candidate is None:
                continue
            try:
                return float(candidate)
            except (TypeError, ValueError):
                continue
        return None

    def _build_detection_status(self, stats: Optional[Dict]) -> Optional[Dict]:
        if not isinstance(stats, dict) or not stats:
            return None

        door_stats = stats.get("door") or {}
        motion_stats = stats.get("motion") or {}
        detection = {
            "door_open": bool(door_stats.get("is_open", False)),
            "variance": door_stats.get("variance", 0),
            "moving": bool(motion_stats.get("is_running", False)),
            "flow_mag": motion_stats.get("flow_mag", 0),
        }
        if stats.get("floor_display") is not None:
            detection["floor_display"] = copy.deepcopy(stats.get("floor_display"))
        if stats.get("occupancy") is not None:
            detection["occupancy"] = copy.deepcopy(stats.get("occupancy"))
        if stats.get("people") is not None:
            detection["people"] = copy.deepcopy(stats.get("people"))
        return detection

    def get_cached_monitor_status(self, elevator_id: str) -> Dict:
        cached = copy.deepcopy(self._monitor_status_cache.get(elevator_id) or {})
        if not cached:
            return {
                "is_running": False,
                "effective_online": False,
                "stream_state": "not_started",
                "latest_frame_available": False,
                "fps": 0,
                "updated_at": None,
            }
        cached.setdefault("is_running", False)
        cached.setdefault("effective_online", False)
        cached.setdefault("stream_state", "unknown")
        cached.setdefault("latest_frame_available", False)
        cached.setdefault("fps", 0)
        return cached

    def _cache_monitor_diagnostics(self, elevator_id: str, diagnostics: Dict) -> Dict:
        diagnostics = diagnostics or {}
        effective_online = diagnostics.get("effective_online")
        if effective_online is None:
            effective_online = (
                diagnostics.get("stream_state") == "streaming"
                and diagnostics.get("latest_frame_available") is True
            )

        return self._update_monitor_status_cache(
            elevator_id,
            {
                "is_running": bool(diagnostics.get("is_running", False)),
                "effective_online": bool(effective_online),
                "stream_state": diagnostics.get("stream_state") or "unknown",
                "latest_frame_available": bool(diagnostics.get("latest_frame_available", False)),
                "last_frame_at": diagnostics.get("last_frame_at"),
                "last_frame_age_seconds": diagnostics.get("last_frame_age_seconds"),
                "fps": diagnostics.get("fps", 0) or 0,
                "last_error": diagnostics.get("last_error"),
            },
        )

    def is_monitor_running(self, elevator_id: str) -> bool:
        monitor = self._monitors.get(elevator_id)
        if not monitor:
            if elevator_id not in self._monitor_status_cache:
                self._update_monitor_status_cache(
                    elevator_id,
                    {
                        "is_running": False,
                        "effective_online": False,
                        "stream_state": "not_started",
                        "latest_frame_available": False,
                        "fps": 0,
                    },
                )
            return False

        try:
            is_running = bool(monitor.is_running())
        except Exception:
            is_running = bool(self._monitor_status_cache.get(elevator_id, {}).get("is_running", False))

        if not is_running:
            self._update_monitor_status_cache(
                elevator_id,
                {
                    "is_running": False,
                    "effective_online": False,
                    "stream_state": "stopped",
                    "latest_frame_available": False,
                    "fps": 0,
                },
            )
            return False

        cached = self._monitor_status_cache.get(elevator_id)
        if cached and "effective_online" in cached:
            return bool(cached.get("effective_online"))

        try:
            diagnostics = monitor.get_diagnostics()
        except Exception:
            return False

        self._cache_monitor_diagnostics(elevator_id, diagnostics)
        if "effective_online" in diagnostics:
            return bool(diagnostics.get("effective_online"))

        return (
            diagnostics.get("stream_state") == "streaming"
            and diagnostics.get("latest_frame_available") is True
        )

    def _handle_state_change(self, context, **kwargs):
        elevator_id = context.elevator_id
        new_state = kwargs.get("new_state")

        elevator = self._elevators.get(elevator_id)
        if elevator:
            state_map = {
                "IDLE": ElevatorStateEnum.IDLE,
                "RUNNING": ElevatorStateEnum.RUNNING,
                "SUSPECT": ElevatorStateEnum.SUSPECT,
                "ALARM": ElevatorStateEnum.ALARM,
            }
            state_key = new_state.value if hasattr(new_state, "value") else str(new_state)
            new_enum_state = state_map.get(state_key)
            if new_enum_state:
                elevator.update_state(new_enum_state)

        self._emit("on_state_change", elevator_id=elevator_id, state=kwargs.get("new_state"))

    def start_alarm_post_processor(self):
        if self._alarm_post_worker and self._alarm_post_worker.is_alive():
            return

        self._alarm_post_worker_stop.clear()
        self._alarm_post_worker = threading.Thread(
            target=self._alarm_post_process_loop,
            name="alarm-post-processor",
            daemon=True,
        )
        self._alarm_post_worker.start()
        self.resume_pending_alarm_media()
        self._cleanup_expired_event_spools()

    def stop_alarm_post_processor(self, *, drain: bool = True, timeout: float = 2.0):
        if drain:
            if self._alarm_post_worker and self._alarm_post_worker.is_alive():
                self.wait_for_alarm_jobs(timeout=timeout)
            else:
                self.process_pending_alarm_jobs()

        self._alarm_post_worker_stop.set()
        if self._alarm_post_worker:
            self._alarm_post_worker.join(timeout=timeout)
        self._alarm_post_worker = None

    def wait_for_alarm_jobs(self, timeout: float = 2.0) -> bool:
        deadline = time.monotonic() + timeout
        while self._alarm_post_queue.unfinished_tasks:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
        return True

    def process_pending_alarm_jobs(self, limit: Optional[int] = None) -> int:
        processed = 0
        while limit is None or processed < limit:
            try:
                job = self._alarm_post_queue.get_nowait()
            except queue.Empty:
                break
            try:
                self._process_alarm_post_job(job)
            finally:
                self._alarm_post_queue.task_done()
            processed += 1
        return processed

    def resume_pending_alarm_media(self, *, elevator_id: Optional[str] = None) -> int:
        """Requeue durable media jobs after a process or monitor restart."""
        queued = 0
        try:
            alarms = self.alarm_service.alarm_repository.list(
                elevator_id=elevator_id,
                limit=1000,
            )
        except Exception as exc:
            self._runtime_log.print(
                "alarm_media_resume_failed",
                f"Alarm media resume lookup failed: {exc}",
                interval_seconds=30.0,
            )
            return 0

        supported = {AlarmType.TRAP, AlarmType.DOOR_BLOCK, AlarmType.DOOR_CYCLE}
        for alarm in alarms:
            if alarm.alarm_type not in supported:
                continue
            video = dict((alarm.extra_data or {}).get("event_video") or {})
            if video.get("success"):
                continue
            if video.get("status") not in {"pending", "retry_scheduled", "retry_queued"} and not video.get("retryable"):
                continue
            retry_at = self._parse_media_retry_at(video.get("next_retry_at"))
            if retry_at is not None and retry_at > datetime.now():
                continue
            elevator = self._elevators.get(alarm.elevator_id)
            if elevator is None:
                continue
            if self._enqueue_alarm_media_job(
                alarm,
                alarm.alarm_type,
                elevator,
                attempt=int(video.get("attempt", 0) or 0),
            ):
                queued += 1
        return queued

    def retry_alarm_media(self, alarm_id: str):
        """Explicitly retry event-video generation without changing alarm state."""
        alarm = self.alarm_service.get_alarm(alarm_id)
        if alarm is None:
            return None
        supported = {AlarmType.TRAP, AlarmType.DOOR_BLOCK, AlarmType.DOOR_CYCLE}
        if alarm.alarm_type not in supported:
            raise ValueError("alarm_event_video_unsupported")
        elevator = self._elevators.get(alarm.elevator_id)
        if elevator is None:
            raise ValueError("alarm_elevator_not_available")

        video = dict((alarm.extra_data or {}).get("event_video") or {})
        if video.get("success"):
            return alarm
        video.update({
            "success": False,
            "status": "retry_requested",
            "retryable": True,
            "attempt": 0,
            "next_retry_at": "",
            "manual_retry_at": datetime.now().isoformat(),
        })
        alarm.extra_data["event_video"] = video
        self._save_alarm_quietly(alarm)
        if not self._enqueue_alarm_media_job(alarm, alarm.alarm_type, elevator, attempt=0):
            self._schedule_alarm_media_retry(alarm, alarm.alarm_type, elevator, attempt=0)
        return alarm

    @staticmethod
    def _parse_media_retry_at(value) -> Optional[datetime]:
        if not isinstance(value, str) or not value:
            return None
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    def _enqueue_alarm_media_job(self, alarm, alarm_type: AlarmType, elevator: Elevator, *, attempt: int) -> bool:
        with self._media_job_lock:
            if alarm.id in self._queued_media_alarm_ids:
                return True
            self._queued_media_alarm_ids.add(alarm.id)
        try:
            self._alarm_post_queue.put_nowait({
                "alarm": alarm,
                "alarm_type": alarm_type,
                "elevator": elevator,
                "media_only": True,
                "media_retry": attempt,
            })
        except queue.Full:
            with self._media_job_lock:
                self._queued_media_alarm_ids.discard(alarm.id)
            return False

        video = dict(alarm.extra_data.get("event_video") or {})
        video.update({"status": "retry_queued", "attempt": attempt, "retryable": True})
        alarm.extra_data["event_video"] = video
        self._save_alarm_quietly(alarm)
        return True

    def _alarm_post_process_loop(self):
        while not self._alarm_post_worker_stop.is_set():
            try:
                job = self._alarm_post_queue.get(timeout=0.2)
            except queue.Empty:
                self._resume_due_alarm_media_if_needed()
                continue
            try:
                self._process_alarm_post_job(job)
            except Exception as exc:
                self._runtime_log.print(
                    "alarm_post_processing_error",
                    f"Alarm post-processing error: {exc}",
                    interval_seconds=30.0,
                )
            finally:
                self._alarm_post_queue.task_done()

    def _resume_due_alarm_media_if_needed(self) -> None:
        now = time.monotonic()
        if now - self._last_media_resume_scan_at < self._media_resume_scan_interval_seconds:
            return
        self._last_media_resume_scan_at = now
        self.resume_pending_alarm_media()

    def _mark_alarm_post_processing(self, alarm, **values):
        current = copy.deepcopy(alarm.extra_data.get("post_processing") or {})
        current.update(values)
        alarm.extra_data["post_processing"] = current

    def _save_alarm_quietly(self, alarm):
        try:
            self.alarm_service.alarm_repository.save(alarm)
        except Exception as exc:
            self._runtime_log.print(
                "alarm_save_error",
                f"Alarm save error: {exc}",
                interval_seconds=30.0,
            )

    def _enqueue_alarm_post_processing(self, alarm, alarm_type: AlarmType, elevator: Elevator):
        self._mark_alarm_post_processing(
            alarm,
            status="queued",
            queued_at=datetime.now().isoformat(),
        )
        self._save_alarm_quietly(alarm)
        job = {
            "alarm": alarm,
            "alarm_type": alarm_type,
            "elevator": elevator,
            "media_retry": 0,
        }
        try:
            self._alarm_post_queue.put_nowait(job)
        except queue.Full:
            self._mark_alarm_post_processing(
                alarm,
                status="failed",
                failed_at=datetime.now().isoformat(),
                error="post_processing_queue_full",
                queue_maxsize=self._alarm_post_queue_maxsize,
            )
            self._save_alarm_quietly(alarm)
            self._schedule_alarm_media_retry(alarm, alarm_type, elevator, attempt=0)
            self._runtime_log.print(
                "alarm_post_queue_full",
                "Alarm post-processing queue is full; alarm kept without snapshot/work-order post-processing",
                interval_seconds=30.0,
            )

    def _process_alarm_post_job(self, job: Dict):
        alarm = job["alarm"]
        alarm_type = job["alarm_type"]
        elevator = job["elevator"]
        if job.get("media_only"):
            try:
                self._process_alarm_media_retry(alarm, alarm_type, elevator, int(job.get("media_retry", 0) or 0))
            finally:
                with self._media_job_lock:
                    self._queued_media_alarm_ids.discard(alarm.id)
            return
        self._mark_alarm_post_processing(
            alarm,
            status="processing",
            started_at=datetime.now().isoformat(),
        )

        try:
            self._attach_alarm_snapshot(alarm, alarm_type)
            assignee = self.assignee_repository.get(elevator.assignee_id) if elevator.assignee_id else None
            work_order = self.work_order_service.create_work_order(alarm, assignee=assignee)
            self._mark_alarm_post_processing(
                alarm,
                status="completed",
                completed_at=datetime.now().isoformat(),
                work_order_id=getattr(work_order, "id", ""),
            )
        except Exception as exc:
            self._mark_alarm_post_processing(
                alarm,
                status="failed",
                failed_at=datetime.now().isoformat(),
                error=str(exc),
            )
        finally:
            self._save_alarm_quietly(alarm)
        self._schedule_alarm_media_retry(alarm, alarm_type, elevator, attempt=0)

    def _handle_alarm(self, context, **kwargs):
        elevator_id = context.elevator_id
        elevator = self._elevators.get(elevator_id)
        if elevator:
            self._create_monitor_alarm(elevator, AlarmType.TRAP, context)

    def _handle_door_block(self, context, **kwargs):
        elevator_id = context.elevator_id
        elevator = self._elevators.get(elevator_id)

        if elevator:
            self._create_monitor_alarm(elevator, AlarmType.DOOR_BLOCK, context, **kwargs)

    def _handle_door_cycle(self, context, **kwargs):
        elevator_id = context.elevator_id
        elevator = self._elevators.get(elevator_id)

        if elevator:
            self._create_monitor_alarm(elevator, AlarmType.DOOR_CYCLE, context, **kwargs)

    def _create_monitor_alarm(self, elevator: Elevator, alarm_type: AlarmType, context, **details):
        """Create any monitor-originated alarm through one evidence contract."""
        if self.alarm_service.check_alarm_exists(elevator.id, alarm_type):
            return None
        if alarm_type == AlarmType.TRAP:
            alarm = self.alarm_service.create_trap_alarm(elevator)
        elif alarm_type == AlarmType.DOOR_BLOCK:
            alarm = self.alarm_service.create_door_block_alarm(elevator)
            reason = details.get('obstruction_reason', 'visible_stationary_target')
            alarm.extra_data['door_obstruction'] = {
                'reason': reason, 'object_identified': False,
                'evidence': details.get('obstruction_evidence', {}),
                'open_seconds': getattr(context, 'door_timer', 0),
            }
            if reason == 'repeated_failed_closure':
                alarm.description = '电梯门多次关门未成功，疑似关门受阻，请检查门缝、地坎或门机；未识别异物种类。'
        elif alarm_type == AlarmType.DOOR_CYCLE:
            cycle_count = details.get("cycle_count")
            alarm = self.alarm_service.create_door_cycle_alarm(elevator, cycle_count=cycle_count)
            alarm.extra_data["door_cycle"] = {
                "cycle_count": cycle_count,
                "window_seconds": details.get("window_seconds"),
                "threshold": details.get("threshold"),
            }
        else:
            raise ValueError(f"unsupported_monitor_alarm_type:{alarm_type}")

        self._capture_alarm_trigger_evidence(alarm, elevator, context)
        self._enqueue_alarm_post_processing(alarm, alarm_type, elevator)
        self._emit("on_alarm", alarm=alarm)
        return alarm

    def _capture_alarm_trigger_evidence(self, alarm, elevator: Elevator, context) -> None:
        """Freeze diagnostic evidence at the alarm edge before async media work."""
        monitor = self._monitors.get(elevator.id)
        latest_stats: Dict[str, Any] = {}
        sample = self._freeze_alarm_sample(alarm, monitor)
        if sample:
            latest_stats = sample.get('stats') or {}
        if monitor and callable(getattr(monitor, "get_latest_stats", None)):
            try:
                if not sample:
                    latest_stats = copy.deepcopy(monitor.get_latest_stats() or {})
            except Exception:
                latest_stats = {}

        occupancy = latest_stats.get("occupancy") if isinstance(latest_stats, dict) else {}
        ai_result = occupancy.get("ai") if isinstance(occupancy, dict) else {}
        ai_result = ai_result if isinstance(ai_result, dict) else {}
        detections = ai_result.get("detections") if isinstance(ai_result.get("detections"), list) else []
        profile = getattr(elevator, "recognition_profile", None)
        profile_version = int(getattr(profile, "version", 0) or 0)
        config_snapshot = elevator.config.to_dict()
        state_snapshot = context.to_dict() if callable(getattr(context, "to_dict", None)) else {
            "state": getattr(getattr(context, "state", None), "value", getattr(context, "state", None)),
            "trap_timer": getattr(context, "trap_timer", None),
            "door_timer": getattr(context, "door_timer", None),
        }

        alarm.extra_data["trigger_evidence"] = {
            "captured_at": datetime.now().isoformat(),
            "state": state_snapshot,
            "door": copy.deepcopy(latest_stats.get("door") or {}),
            "occupancy": copy.deepcopy(occupancy or {}),
            "evidence_consensus": copy.deepcopy(latest_stats.get("evidence_consensus") or {}),
            "trajectory": {
                "active_track_ids": copy.deepcopy(ai_result.get("active_track_ids") or []),
                "detections": copy.deepcopy(detections),
            },
            "parameter_version": profile_version,
            'sample': copy.deepcopy(alarm.extra_data.get('event_sample') or {}),
        }
        alarm.extra_data["parameter_snapshot"] = {
            "recognition_profile_version": profile_version,
            "recognition_profile_status": str(getattr(profile, "status", "base") or "base"),
            "config": config_snapshot,
        }
        spool = self._capture_alarm_event_spool(alarm, monitor)
        alarm.extra_data["event_video"] = {
            "success": False,
            "status": "pending",
            "attempt": 0,
            "reason": "awaiting_media_post_processing",
            "requested_at": datetime.now().isoformat(),
            **spool,
        }
        if latest_stats:
            alarm.extra_data["detection_snapshot"] = {
                "captured_at": datetime.now().isoformat(),
                "source": "alarm_trigger",
                "stats": latest_stats,
            }

    def _freeze_alarm_sample(self, alarm, monitor):
        sample = None
        if monitor is not None:
            getter = getattr(monitor, 'get_decision_sample', None)
            try:
                if callable(getter):
                    sample = getter(trigger=True)
                    if sample:
                        sample['source'] = 'decision_frame_at_trigger'
                        sample['paired'] = True
                else:
                    # Legacy engines: only acquire once, at the alarm edge.
                    # A later postprocessor must never substitute a newer frame.
                    frame = None
                    near = getattr(monitor, 'get_frame_near', None)
                    if callable(near):
                        frame = near(alarm.occurred_at)
                    source = 'trigger_buffer' if frame is not None else 'frame_frozen_at_trigger'
                    if frame is None:
                        latest = getattr(monitor, 'get_latest_frame', None)
                        frame = latest() if callable(latest) else None
                    if frame is not None:
                        stats = monitor.get_latest_stats() if callable(getattr(monitor, 'get_latest_stats', None)) else {}
                        sample = dict(frame=frame.copy(), stats=copy.deepcopy(stats or {}),
                                      source=source, paired=False, captured_at=None, frame_id=None)
            except Exception:
                sample = None
        metadata = dict(available=False, paired=False, reason='trigger_frame_unavailable',
                        event_at=alarm.occurred_at.isoformat(), frozen_at=datetime.now().isoformat())
        if sample and sample.get('frame') is not None:
            frame = sample['frame']
            with self._frozen_alarm_lock:
                self._frozen_alarm_samples[alarm.id] = sample
                while (len(self._frozen_alarm_samples) > 32 or
                       sum(s['frame'].nbytes for s in self._frozen_alarm_samples.values()) > 32*1024*1024):
                    self._frozen_alarm_samples.pop(next(iter(self._frozen_alarm_samples)))
                available = alarm.id in self._frozen_alarm_samples
            metadata.update(available=available, paired=bool(sample.get('paired')), source=sample.get('source'),
                frame_id=sample.get('frame_id'), captured_at=sample.get('captured_at'),
                processed_at=sample.get('processed_at'),
                reason='' if available else 'trigger_frame_cache_limit')
        alarm.extra_data['event_sample'] = metadata
        return sample

    def _capture_alarm_event_spool(self, alarm, monitor) -> Dict[str, Any]:
        """Persist a bounded snapshot of the event ring buffer at trigger time."""
        if monitor is None:
            return {"retryable": False, "spool_reason": "monitor_not_running"}
        get_frames = getattr(monitor, "get_event_recording_frames", None)
        if not callable(get_frames):
            return {"retryable": False, "spool_reason": "event_recording_unavailable"}
        try:
            items = get_frames(getattr(alarm, "occurred_at", None))
        except Exception as exc:
            return {
                "retryable": True,
                "spool_reason": f"event_recording_lookup_failed:{exc}",
            }
        frames = [item.get("frame") for item in items if isinstance(item, dict) and item.get("frame") is not None]
        if len(frames) < 2:
            return {
                "retryable": True,
                "spool_reason": "event_recording_frames_insufficient",
                "spool_frame_count": len(frames),
            }
        try:
            configured_fps = float(getattr(getattr(monitor, "config", None), "event_recording_fps", 4.0) or 4.0)
            path, frame_count, fps = self._save_alarm_event_spool(
                alarm=alarm,
                frames=frames,
                fps=configured_fps,
            )
        except Exception as exc:
            return {
                "retryable": True,
                "spool_reason": f"event_spool_save_failed:{exc}",
            }
        return {
            "retryable": True,
            "spool_path": path,
            "spool_frame_count": frame_count,
            "spool_fps": fps,
            "spool_captured_at": datetime.now().isoformat(),
        }

    def _save_alarm_event_spool(self, *, alarm, frames, fps: float) -> tuple[str, int, float]:
        step = max(1, int(np.ceil(len(frames) / self._event_video_spool_max_frames)))
        selected = frames[::step]
        first = selected[0]
        height, width = first.shape[:2]
        largest_dimension = max(height, width)
        if largest_dimension > self._event_video_spool_max_dimension:
            scale = self._event_video_spool_max_dimension / largest_dimension
            width = max(2, int(round(width * scale)))
            height = max(2, int(round(height * scale)))
        normalized = []
        for frame in selected:
            if frame is None:
                continue
            candidate = frame
            if candidate.shape[:2] != (height, width):
                candidate = cv2.resize(candidate, (width, height), interpolation=cv2.INTER_AREA)
            normalized.append(candidate.copy())
        if len(normalized) < 2:
            raise RuntimeError("event_spool_frames_insufficient")

        effective_fps = max(1.0, float(fps or 4.0) / step)
        date_dir = datetime.now().strftime("%Y-%m-%d")
        alarm_dir = self._alarm_snapshot_root / date_dir / f"elevator-{alarm.elevator_id}"
        alarm_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"{alarm.alarm_type.value}_{alarm.id}_event_spool.npz"
        destination = alarm_dir / file_name
        temporary = destination.with_suffix(".tmp")
        with temporary.open("wb") as handle:
            np.savez_compressed(handle, frames=np.stack(normalized), fps=np.array([effective_fps]))
        os.replace(temporary, destination)
        relative = Path("logs") / "alarms" / date_dir / f"elevator-{alarm.elevator_id}" / file_name
        self._cleanup_expired_event_spools_if_needed()
        return str(relative).replace("\\", "/"), len(normalized), effective_fps

    def _load_alarm_event_spool(self, path_text: str) -> tuple[list, float] | None:
        relative = Path(str(path_text or "").replace("\\", "/"))
        root = self._alarm_snapshot_root.parent.parent.resolve()
        path = (root / relative).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            return None
        if not path.exists() or path.suffix.lower() != ".npz":
            return None
        try:
            with np.load(path, allow_pickle=False) as stored:
                frames = [frame.copy() for frame in stored["frames"]]
                fps_values = stored.get("fps")
                fps = float(fps_values[0]) if fps_values is not None and len(fps_values) else 4.0
        except Exception:
            return None
        return (frames, max(1.0, fps)) if len(frames) >= 2 else None

    def _remove_alarm_event_spool(self, path_text: str) -> None:
        relative = Path(str(path_text or "").replace("\\", "/"))
        root = self._alarm_snapshot_root.parent.parent.resolve()
        path = (root / relative).resolve()
        try:
            path.relative_to(root)
            path.unlink(missing_ok=True)
        except (ValueError, OSError):
            return

    def _cleanup_expired_event_spools_if_needed(self) -> None:
        now = time.monotonic()
        last_run = getattr(self, "_last_event_spool_cleanup_at", 0.0)
        if now - last_run < 3600.0:
            return
        self._last_event_spool_cleanup_at = now
        self._cleanup_expired_event_spools()

    def _cleanup_expired_event_spools(self) -> None:
        if not self._alarm_snapshot_root.exists():
            return
        now = time.time()
        candidates = []
        for path in self._alarm_snapshot_root.rglob("*_event_spool.npz"):
            try:
                stat = path.stat()
            except OSError:
                continue
            if now - stat.st_mtime > self._event_video_spool_retention_seconds:
                try:
                    path.unlink()
                except OSError:
                    pass
                continue
            candidates.append((path, stat.st_mtime, stat.st_size))

        total_size = sum(item[2] for item in candidates)
        for path, _, size in sorted(candidates, key=lambda item: item[1]):
            if total_size <= self._event_video_spool_max_bytes:
                break
            try:
                path.unlink()
                total_size -= size
            except OSError:
                continue

    def _process_alarm_media_retry(self, alarm, alarm_type: AlarmType, elevator: Elevator, attempt: int) -> None:
        monitor = self._monitors.get(alarm.elevator_id)
        self._attach_alarm_event_video(alarm, alarm_type, monitor)
        self._save_alarm_quietly(alarm)
        self._schedule_alarm_media_retry(alarm, alarm_type, elevator, attempt=attempt)

    def _schedule_alarm_media_retry(self, alarm, alarm_type: AlarmType, elevator: Elevator, *, attempt: int) -> None:
        video = dict(alarm.extra_data.get("event_video") or {})
        if video.get("success"):
            return
        reason = str(video.get("reason") or video.get("spool_reason") or "")
        retryable = bool(video.get("retryable")) or reason.startswith((
            "event_recording_frames_insufficient",
            "event_recording_lookup_failed",
            "event_spool_save_failed",
            "event_spool_unavailable",
        ))
        if not retryable or attempt >= self._alarm_media_retry_limit:
            video["status"] = "failed"
            video["attempt"] = attempt
            video["retryable"] = False
            alarm.extra_data["event_video"] = video
            self._save_alarm_quietly(alarm)
            return

        next_attempt = attempt + 1
        video.update({
            "status": "retry_scheduled",
            "attempt": next_attempt,
            "retryable": True,
            "next_retry_at": (datetime.now() + timedelta(seconds=1)).isoformat(),
        })
        alarm.extra_data["event_video"] = video
        self._save_alarm_quietly(alarm)

        def enqueue_retry():
            if not self._enqueue_alarm_media_job(
                alarm,
                alarm_type,
                elevator,
                attempt=next_attempt,
            ):
                alarm.extra_data["event_video"] = {
                    **dict(alarm.extra_data.get("event_video") or {}),
                    "status": "retry_scheduled",
                    "reason": "media_retry_queue_full",
                    "attempt": next_attempt,
                    "retryable": True,
                    "next_retry_at": (datetime.now() + timedelta(seconds=1)).isoformat(),
                }
                self._save_alarm_quietly(alarm)

        retry_timer = threading.Timer(1.0, enqueue_retry)
        retry_timer.daemon = True
        retry_timer.start()

    def _handle_notification(self, notification_type=None, context=None, **kwargs):
        elevator_id = getattr(context, "elevator_id", None)
        self._emit(
            "on_notification",
            elevator_id=elevator_id,
            notification_type=notification_type,
        )

    def _handle_monitor_stats(self, elevator_id: str, stats: Optional[Dict]):
        if not stats:
            return

        self._latest_stats_cache[elevator_id] = {
            "stats": copy.deepcopy(stats),
            "updated_at": datetime.now(),
        }
        status_update = {
            "is_running": True,
            "effective_online": True,
            "stream_state": "streaming",
            "latest_frame_available": True,
        }
        fps = self._extract_stats_fps(stats)
        if fps is not None:
            status_update["fps"] = fps
        detection = self._build_detection_status(stats)
        if detection is not None:
            status_update["detection"] = detection
        self._update_monitor_status_cache(elevator_id, status_update)
        self._emit("on_stats", elevator_id=elevator_id, stats=stats)

    def _attach_alarm_snapshot(self, alarm, alarm_type: AlarmType):
        return self.alarm_evidence.attach_alarm_snapshot(alarm, alarm_type)

    def _attach_alarm_snapshot_impl(self, alarm, alarm_type: AlarmType):
        monitor = self._monitors.get(alarm.elevator_id)
        capture_meta = {
            "success": False,
            "reason": "monitor_not_running",
        }
        latest_stats = None
        with self._frozen_alarm_lock:
            frozen = self._frozen_alarm_samples.get(alarm.id)
        if 'event_sample' in alarm.extra_data:
            if frozen is None:
                alarm.extra_data['snapshot_capture'] = dict(success=False, reason='frozen_trigger_frame_unavailable',
                    source='none', event_at=alarm.occurred_at.isoformat())
                self._attach_alarm_evidence_frames(alarm, alarm_type, monitor)
                self._attach_alarm_event_video(alarm, alarm_type, monitor)
                self._save_alarm_quietly(alarm)
                return
            latest_stats = frozen.get('stats') or {}
            frame = frozen['frame'].copy()
            ai = self._extract_ai_detection_result(latest_stats) or {}
            matched = bool(frozen.get('frame_id') is not None and ai.get('frame_id') == frozen.get('frame_id'))
            if matched:
                frame, annotated = self._annotate_alarm_snapshot_frame(frame, latest_stats)
            else:
                annotated = False
            try:
                saved_path = self._save_alarm_snapshot(elevator_id=alarm.elevator_id,alarm_id=alarm.id,
                                                       alarm_type=alarm_type,frame=frame)
                alarm.images = [saved_path]
                alarm.extra_data['snapshot_capture'] = dict(success=True,saved_at=datetime.now().isoformat(),
                    source=frozen.get('source'),captured_at=frozen.get('captured_at'),frame_id=frozen.get('frame_id'),
                    paired=bool(frozen.get('paired')),annotated=annotated,
                    annotation_alignment='same_source_frame' if matched else 'unverified_raw_image_only')
                with self._frozen_alarm_lock:
                    self._frozen_alarm_samples.pop(alarm.id,None)
            except Exception:
                alarm.extra_data['snapshot_capture'] = dict(success=False,reason='frozen_snapshot_save_failed')
            self._attach_alarm_evidence_frames(alarm, alarm_type, monitor)
            self._attach_alarm_event_video(alarm, alarm_type, monitor)
            self._save_alarm_quietly(alarm)
            return

        if not monitor and frozen is None:
            alarm.extra_data["snapshot_capture"] = capture_meta
            self.alarm_service.alarm_repository.save(alarm)
            return

        get_latest_stats = getattr(monitor, "get_latest_stats", None)
        if callable(get_latest_stats):
            latest_stats = get_latest_stats()
            if latest_stats and "detection_snapshot" not in alarm.extra_data:
                alarm.extra_data["detection_snapshot"] = {
                    "captured_at": datetime.now().isoformat(),
                    "stats": copy.deepcopy(latest_stats),
                }

        frame = None
        frame_source = ""
        get_frame_near = getattr(monitor, "get_frame_near", None)
        if callable(get_frame_near):
            frame = get_frame_near(getattr(alarm, "occurred_at", None))
            if frame is not None:
                frame_source = "trigger_buffer"

        if frame is None:
            frame = monitor.get_latest_frame()
            if frame is not None:
                frame_source = "latest_frame_fallback"

        if frame is None:
            capture_meta["reason"] = "latest_frame_unavailable"
            alarm.extra_data["snapshot_capture"] = capture_meta
            self.alarm_service.alarm_repository.save(alarm)
            return

        frame, annotated = self._annotate_alarm_snapshot_frame(frame, latest_stats)
        try:
            saved_path = self._save_alarm_snapshot(
                elevator_id=alarm.elevator_id,
                alarm_id=alarm.id,
                alarm_type=alarm_type,
                frame=frame,
            )
            alarm.images = [saved_path]
            capture_meta = {
                "success": True,
                "saved_at": datetime.now().isoformat(),
                "source": frame_source or "latest_frame_fallback",
                "annotated": annotated,
            }
        except Exception as exc:
            capture_meta["reason"] = f"snapshot_save_failed:{exc}"

        alarm.extra_data["snapshot_capture"] = capture_meta
        self._attach_alarm_evidence_frames(alarm, alarm_type, monitor)
        self._attach_alarm_event_video(alarm, alarm_type, monitor)
        self.alarm_service.alarm_repository.save(alarm)

    def _annotate_alarm_snapshot_frame(self, frame, latest_stats: Optional[Dict]) -> tuple:
        ai_result = self._extract_ai_detection_result(latest_stats)
        if not ai_result:
            return frame, False
        try:
            return AIVisionDetector().annotate_frame(frame, ai_result), True
        except Exception:
            return frame, False

    def _extract_ai_detection_result(self, latest_stats: Optional[Dict]) -> Optional[Dict]:
        if not isinstance(latest_stats, dict):
            return None
        occupancy = latest_stats.get("occupancy")
        if not isinstance(occupancy, dict):
            return None
        ai_result = occupancy.get("ai")
        if not isinstance(ai_result, dict):
            return None
        detections = ai_result.get("detections")
        if not detections:
            return None
        return ai_result

    def _save_alarm_snapshot(self, elevator_id: str, alarm_id: str, alarm_type: AlarmType, frame) -> str:
        date_dir = datetime.now().strftime("%Y-%m-%d")
        alarm_dir = self._alarm_snapshot_root / date_dir / f"elevator-{elevator_id}"
        alarm_dir.mkdir(parents=True, exist_ok=True)

        file_name = f"{alarm_type.value}_{alarm_id}.jpg"
        file_path = alarm_dir / file_name
        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            raise RuntimeError("jpeg_encode_failed")

        file_path.write_bytes(buffer.tobytes())
        relative_path = Path("logs") / "alarms" / date_dir / f"elevator-{elevator_id}" / file_name
        return str(relative_path).replace("\\", "/")

    def _attach_alarm_evidence_frames(self, alarm, alarm_type: AlarmType, monitor) -> None:
        capture_meta = {
            "success": False,
            "reason": "evidence_frames_unavailable",
            "frame_count": 0,
        }
        get_evidence_frames_near = getattr(monitor, "get_evidence_frames_near", None)
        if not callable(get_evidence_frames_near):
            alarm.extra_data["evidence_capture"] = capture_meta
            return

        try:
            evidence_items = get_evidence_frames_near(getattr(alarm, "occurred_at", None), limit=5)
        except Exception as exc:
            capture_meta["reason"] = f"evidence_frame_lookup_failed:{exc}"
            alarm.extra_data["evidence_capture"] = capture_meta
            return

        if not evidence_items:
            alarm.extra_data["evidence_capture"] = capture_meta
            return

        saved_frames = []
        try:
            for index, item in enumerate(evidence_items):
                frame = item.get("frame") if isinstance(item, dict) else None
                if frame is None:
                    continue
                saved_path = self._save_alarm_evidence_frame(
                    elevator_id=alarm.elevator_id,
                    alarm_id=alarm.id,
                    alarm_type=alarm_type,
                    frame=frame,
                    index=index,
                )
                saved_frames.append(
                    {
                        "path": saved_path,
                        "captured_at": (
                            item.get("captured_at").isoformat()
                            if hasattr(item.get("captured_at"), "isoformat")
                            else item.get("captured_at")
                        ),
                        "delta_seconds": item.get("delta_seconds"),
                        'offset_seconds': item.get('offset_seconds'),
                    }
                )
        except Exception as exc:
            capture_meta["reason"] = f"evidence_frame_save_failed:{exc}"
            alarm.extra_data["evidence_capture"] = capture_meta
            return

        if not saved_frames:
            alarm.extra_data["evidence_capture"] = capture_meta
            return

        existing_images = list(alarm.images or [])
        for item in saved_frames:
            if item["path"] not in existing_images:
                existing_images.append(item["path"])
        alarm.images = existing_images
        alarm.extra_data["evidence_frames"] = saved_frames
        alarm.extra_data["evidence_capture"] = {
            "success": True,
            "saved_at": datetime.now().isoformat(),
            "frame_count": len(saved_frames),
            "source": "trigger_buffer",
        }

    def _attach_alarm_event_video(self, alarm, alarm_type: AlarmType, monitor=None) -> None:
        metadata = {
            **dict(alarm.extra_data.get("event_video") or {}),
            "success": False,
            "status": "failed",
            "reason": "event_recording_unavailable",
            "frame_count": 0,
        }
        spool_path = str(metadata.get("spool_path") or "")
        spool = self._load_alarm_event_spool(spool_path) if spool_path else None
        if spool is not None:
            frames, spool_fps = spool
            try:
                saved_path = self._save_alarm_event_video(
                    elevator_id=alarm.elevator_id,
                    alarm_id=alarm.id,
                    alarm_type=alarm_type,
                    frames=frames,
                    fps=spool_fps,
                )
            except Exception as exc:
                metadata.update({
                    "reason": f"event_video_save_failed:{exc}",
                    "retryable": True,
                })
                alarm.extra_data["event_video"] = metadata
                return
            self._remove_alarm_event_spool(spool_path)
            metadata.update({
                "success": True,
                "status": "ready",
                "retryable": False,
                "path": saved_path,
                "frame_count": len(frames),
                "fps": spool_fps,
                "source": "trigger_frame_spool",
                "saved_at": datetime.now().isoformat(),
                "spool_consumed": True,
            })
            alarm.extra_data["event_video"] = metadata
            return
        if spool_path:
            metadata.update({
                "reason": "event_spool_unavailable",
                "retryable": True,
            })
        if monitor is None:
            metadata["reason"] = metadata.get("reason") or "monitor_not_running"
            alarm.extra_data["event_video"] = metadata
            return
        get_frames = getattr(monitor, "get_event_recording_frames", None)
        if not callable(get_frames):
            alarm.extra_data["event_video"] = metadata
            return
        try:
            items = get_frames(getattr(alarm, "occurred_at", None))
        except Exception as exc:
            metadata["reason"] = f"event_recording_lookup_failed:{exc}"
            metadata["retryable"] = True
            alarm.extra_data["event_video"] = metadata
            return
        frames = [item.get("frame") for item in items if isinstance(item, dict) and item.get("frame") is not None]
        if len(frames) < 2:
            metadata["reason"] = "event_recording_frames_insufficient"
            metadata["frame_count"] = len(frames)
            metadata["retryable"] = True
            alarm.extra_data["event_video"] = metadata
            return
        try:
            saved_path = self._save_alarm_event_video(
                elevator_id=alarm.elevator_id,
                alarm_id=alarm.id,
                alarm_type=alarm_type,
                frames=frames,
                fps=float(getattr(monitor.config, "event_recording_fps", 4.0) or 4.0),
            )
        except Exception as exc:
            metadata["reason"] = f"event_video_save_failed:{exc}"
            metadata["retryable"] = True
            alarm.extra_data["event_video"] = metadata
            return
        metadata.update({
            "success": True,
            "status": "ready",
            "retryable": False,
            "path": saved_path,
            "frame_count": len(frames),
            "fps": max(1.0, float(getattr(monitor.config, "event_recording_fps", 4.0) or 4.0)),
            "source": "pre_event_ring_buffer",
            "saved_at": datetime.now().isoformat(),
        })
        alarm.extra_data["event_video"] = metadata

    def _save_alarm_event_video(self, *, elevator_id: str, alarm_id: str, alarm_type: AlarmType, frames, fps: float) -> str:
        first = frames[0]
        height, width = first.shape[:2]
        if width <= 0 or height <= 0:
            raise RuntimeError("invalid_event_frame_size")
        date_dir = datetime.now().strftime("%Y-%m-%d")
        alarm_dir = self._alarm_snapshot_root / date_dir / f"elevator-{elevator_id}"
        alarm_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"{alarm_type.value}_{alarm_id}_event.mp4"
        file_path = alarm_dir / file_name
        writer = cv2.VideoWriter(
            str(file_path),
            cv2.VideoWriter_fourcc(*"mp4v"),
            max(1.0, float(fps or 4.0)),
            (int(width), int(height)),
        )
        if not writer.isOpened():
            raise RuntimeError("video_writer_unavailable")
        try:
            for frame in frames:
                if frame.shape[:2] != (height, width):
                    frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
                writer.write(frame)
        finally:
            writer.release()
        if not file_path.exists() or file_path.stat().st_size <= 0:
            raise RuntimeError("event_video_empty")
        return str((Path("logs") / "alarms" / date_dir / f"elevator-{elevator_id}" / file_name)).replace("\\", "/")

    def _save_alarm_evidence_frame(
        self,
        elevator_id: str,
        alarm_id: str,
        alarm_type: AlarmType,
        frame,
        index: int,
    ) -> str:
        date_dir = datetime.now().strftime("%Y-%m-%d")
        alarm_dir = self._alarm_snapshot_root / date_dir / f"elevator-{elevator_id}"
        alarm_dir.mkdir(parents=True, exist_ok=True)

        file_name = f"{alarm_type.value}_{alarm_id}_evidence_{index:02d}.jpg"
        file_path = alarm_dir / file_name
        ok, buffer = cv2.imencode(".jpg", frame)
        if not ok:
            raise RuntimeError("jpeg_encode_failed")

        file_path.write_bytes(buffer.tobytes())
        relative_path = Path("logs") / "alarms" / date_dir / f"elevator-{elevator_id}" / file_name
        return str(relative_path).replace("\\", "/")

    def get_all_status(self) -> List[Dict]:
        result = []
        for elevator in self.get_all_elevators():
            monitor = self._monitors.get(elevator.id)
            cached_status = self._monitor_status_cache.get(elevator.id)
            status = {
                "id": elevator.id,
                "name": elevator.name,
                "location": elevator.get_display_name(),
                "state": elevator.state.value,
                "is_online": (
                    bool(cached_status.get("effective_online"))
                    if cached_status and "effective_online" in cached_status
                    else self.is_monitor_running(elevator.id)
                ),
                "fps": cached_status.get("fps", 0) if cached_status else 0,
                "updated_at": elevator.state_updated_at.isoformat() if elevator.state_updated_at else None,
            }

            if cached_status and cached_status.get("detection"):
                status["detection"] = copy.deepcopy(cached_status.get("detection"))
            elif monitor:
                stats = monitor.get_latest_stats()
                if stats:
                    detection = self._build_detection_status(stats)
                    if detection:
                        status["detection"] = detection
                    fps = self._extract_stats_fps(stats)
                    if fps is not None:
                        status["fps"] = fps
                    self._update_monitor_status_cache(
                        elevator.id,
                        {
                            "effective_online": status["is_online"],
                            "fps": status["fps"],
                            "detection": status.get("detection"),
                        },
                    )
                if not cached_status:
                    try:
                        status["fps"] = monitor.get_status().get("fps", status["fps"])
                    except Exception:
                        pass
                if stats and not status.get("detection"):
                    status["detection"] = {
                        "door_open": stats.get("door", {}).get("is_open", False),
                        "variance": stats.get("door", {}).get("variance", 0),
                        "moving": stats.get("motion", {}).get("is_running", False),
                        "flow_mag": stats.get("motion", {}).get("flow_mag", 0),
                    }
                    if stats.get("floor_display") is not None:
                        status["detection"]["floor_display"] = stats.get("floor_display")

            result.append(status)

        return result

    def get_elevator_stats(self, elevator_id: str) -> Optional[Dict]:
        monitor = self._monitors.get(elevator_id)
        if not monitor:
            return None

        stats = monitor.get_latest_stats()
        if stats:
            cached_stats = copy.deepcopy(stats)
            self._attach_runtime_fps(cached_stats, monitor=monitor)
            self._latest_stats_cache[elevator_id] = {
                "stats": cached_stats,
                "updated_at": datetime.now(),
            }
            return self._decorate_runtime_stats(
                cached_stats,
                stats_state="live",
                stats_recovered=False,
                updated_at=self._latest_stats_cache[elevator_id]["updated_at"],
            )

        cached = self._latest_stats_cache.get(elevator_id)
        if cached:
            diagnostics = monitor.get_diagnostics() if hasattr(monitor, "get_diagnostics") else {}
            cached_stats = copy.deepcopy(cached.get("stats") or {})
            self._attach_runtime_fps(cached_stats, monitor=monitor, diagnostics=diagnostics)
            return self._decorate_runtime_stats(
                cached_stats,
                stats_state=self._derive_recovered_stats_state(diagnostics),
                stats_recovered=True,
                updated_at=cached.get("updated_at"),
            )
        return None

    def _attach_runtime_fps(self, stats: Dict, *, monitor=None, diagnostics: Optional[Dict] = None) -> Dict:
        fps = self._extract_stats_fps(stats)
        if fps is None and isinstance(diagnostics, dict):
            fps = self._extract_stats_fps(diagnostics)
        if fps is None and monitor is not None and hasattr(monitor, "get_status"):
            try:
                fps = self._extract_stats_fps(monitor.get_status())
            except Exception:
                fps = None
        if fps is not None:
            stats["fps"] = fps
        return stats

    def _derive_recovered_stats_state(self, diagnostics: Optional[Dict]) -> str:
        stream_state = str((diagnostics or {}).get("stream_state") or "").strip().lower()
        first_frame_received = (diagnostics or {}).get("first_frame_received")
        if stream_state == "waiting_for_frame" or first_frame_received is False:
            return "warming_up"
        return "recovering"

    def _decorate_runtime_stats(
        self,
        stats: Dict,
        *,
        stats_state: str,
        stats_recovered: bool,
        updated_at,
    ) -> Dict:
        payload = copy.deepcopy(stats or {})
        payload["stats_state"] = stats_state
        payload["stats_recovered"] = stats_recovered
        payload["stats_updated_at"] = updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at
        return payload

    def get_alarming_elevators(self) -> List[Elevator]:
        return [elevator for elevator in self.get_all_elevators() if elevator.is_alarming()]

    def start_all_monitors(self):
        self.monitor_lifecycle.start_all_monitors()

    def stop_all_monitors(self):
        self.monitor_lifecycle.stop_all_monitors()

    def shutdown(self):
        self.smoking.close()
        self.stop_alarm_post_processor(drain=True)
        self.live_preview_manager.stop_all()
        self.stop_all_monitors()
