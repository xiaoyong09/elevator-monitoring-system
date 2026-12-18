"""
Elevator monitoring pipeline.

This module combines the state machine, door detection, motion detection,
ROI management, frame processing, and event callbacks for one elevator.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime
import os
import hashlib
import math
import copy
from pathlib import Path
import queue
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

from .ai_vision_detector import AIVisionConfig, AIVisionDetector
from .door_detector import DoorDetection, DoorROI, AdaptiveDoorDetector, DoorState
from .evidence_consensus import EvidenceConsensus, EvidenceConsensusConfig, ai_observation_time
from .motion_detector import MotionConfig, MotionDetector
from .occupancy_detector import OccupancyDetector
from .roi_manager import ROI, ROIManager
from .state_machine import StateConfig, StateMachine
from .doorway_obstruction import DoorwayObstruction, FailedClosureEvidence
from ..utils.opencv_compat import (
    CaptureSettings,
    apply_capture_tuning,
    build_capture_attempts,
    build_capture_open_params,
    create_video_capture,
    normalize_capture_vendor_hint,
    read_capture_size,
)
from ..utils.rate_limited_log import RateLimitedPrinter
from ..utils.preview_cache import PreviewCache


@dataclass
class ElevatorConfig:
    """Runtime configuration for one elevator monitor."""

    elevator_id: str = ""
    elevator_name: str = ""
    rtsp_url: str = ""
    camera_vendor: str = ""
    camera_model: str = ""

    suspect_threshold: int = 90
    tip_notification_time: int = 20
    door_block_time: int = 60
    door_block_quiet_time: int = 3
    door_stable_time: int = 3

    door_variance_threshold: float = 500.0
    door_consecutive_frames: int = 5
    door_cycle_window_seconds: int = 120
    door_cycle_count_threshold: int = 3
    door_cycle_cooldown: int = 120

    # Balanced defaults for smoother monitoring without maxing out CPU.
    flow_threshold: float = 0.5
    floor_display_stable_stop_seconds: float = 2.0
    door_block_flow_grace_seconds: float = 6.0
    diff_threshold_ratio: float = 0.1
    process_interval: float = 0.1
    frame_skip: int = 0
    stale_after_seconds: float = 5.0
    max_read_failures: int = 5
    reconnect_delay_seconds: float = 1.0
    capture_open_timeout_msec: int = 3000
    capture_read_timeout_msec: int = 1000

    # A configured person model is required for trapped-person candidates.
    ai_vision_enabled: bool = False
    ai_vision_backend: str = "opencv_dnn_onnx"
    ai_vision_model_path: str = ""
    ai_vision_input_size: int = 640
    ai_vision_confidence_threshold: float = 0.35
    ai_vision_nms_threshold: float = 0.45
    ai_vision_min_interval_seconds: float = 1.0
    ai_vision_trigger_mode: str = "always"
    ai_vision_person_confirm_threshold: float = 0.55
    ai_vision_dnn_engine: str = "auto"
    ai_vision_runtime: str = ""
    ai_vision_pool_size: int = 0
    motion_region_min_active_count: int = 1
    event_recording_enabled: bool = True
    event_recording_pre_seconds: float = 12.0
    event_recording_fps: float = 4.0
    evidence_short_window_seconds: float = 3.0
    evidence_review_window_seconds: float = 8.0
    ai_result_max_age_seconds: float = 3.0

    def to_state_config(self) -> StateConfig:
        return StateConfig(
            suspect_threshold=self.suspect_threshold,
            tip_notification_time=self.tip_notification_time,
            door_block_time=self.door_block_time,
            door_block_quiet_time=self.door_block_quiet_time,
            door_stable_time=self.door_stable_time,
            motion_threshold=self.flow_threshold,
            door_variance_threshold=self.door_variance_threshold,
            consecutive_frames=self.door_consecutive_frames,
            door_cycle_window_seconds=self.door_cycle_window_seconds,
            door_cycle_count_threshold=self.door_cycle_count_threshold,
            door_cycle_cooldown=self.door_cycle_cooldown,
        )

    def to_motion_config(self) -> MotionConfig:
        return MotionConfig(
            flow_threshold=self.flow_threshold,
            diff_threshold_ratio=self.diff_threshold_ratio,
        )

    def to_ai_vision_config(self) -> AIVisionConfig:
        return AIVisionConfig(
            enabled=bool(self.ai_vision_enabled),
            backend=self.ai_vision_backend,
            model_path=self.ai_vision_model_path,
            input_size=int(self.ai_vision_input_size),
            confidence_threshold=float(self.ai_vision_confidence_threshold),
            nms_threshold=float(self.ai_vision_nms_threshold),
            min_interval_seconds=float(self.ai_vision_min_interval_seconds),
            # Old candidate-only settings must not hide occupants already in
            # the cabin at startup or occupants absorbed into a background.
            trigger_mode="always",
            person_confirm_threshold=float(self.ai_vision_person_confirm_threshold),
            dnn_engine=self.ai_vision_dnn_engine,
            result_max_age_seconds=self.ai_result_max_age_seconds,
            runtime=str(self.ai_vision_runtime or ""),
            pool_size=int(self.ai_vision_pool_size or 0),
        )


class ElevatorMonitor:
    """
    Elevator monitor that processes one RTSP stream.

    The monitor favors stability over raw responsiveness. Dynamic sampling
    reduces CPU usage by sampling more aggressively when the elevator is idle.
    """

    def __init__(self, config: ElevatorConfig):
        self.config = config
        self.elevator_id = config.elevator_id
        self._frame_skip = max(0, int(config.frame_skip))
        self._process_interval = max(0.01, float(config.process_interval))
        self._last_process_at: Optional[float] = None
        self._last_state_tick_at: Optional[float] = None
        self._pipeline_timing: Dict[str, Any] = {}
        self._motion_fps_threshold = max(0.35, float(config.flow_threshold))
        self._stale_after_seconds = max(0.5, float(config.stale_after_seconds))
        self._max_read_failures = max(1, int(config.max_read_failures))
        self._reconnect_delay_seconds = max(0.1, float(config.reconnect_delay_seconds))
        self._capture_open_timeout_msec = max(500, int(config.capture_open_timeout_msec))
        self._capture_read_timeout_msec = max(500, int(config.capture_read_timeout_msec))
        self._frozen_repeat_seconds_threshold = max(20.0, self._stale_after_seconds * 4)
        self._frozen_repeat_count_threshold = 30
        self._floor_display_change_threshold = 0.08
        self._floor_display_recent_window_seconds = 3.0
        self._floor_display_stable_stop_seconds = max(
            0.5,
            float(config.floor_display_stable_stop_seconds),
        )
        self._floor_display_recent_change_seconds = 0.0
        self._floor_display_stable_seconds = 0.0
        self._floor_display_patch: Optional[np.ndarray] = None
        self._running_candidate_seconds = 0.0
        self._floor_change_events = deque()
        self._last_running_frame_at = None
        self._running_evidence = dict(confirmed=False, source='unavailable', reason='not_observed')
        self._door_block_suppression_grace_seconds = self._resolve_door_block_suppression_grace_seconds()
        self._door_block_suppression_grace_remaining = 0.0
        self._last_door_block_suppression_reason = ""
        self._doorway_previous_gray: Optional[np.ndarray] = None
        self._doorway_reference_gray: Optional[np.ndarray] = None
        self._doorway_stationary_seconds = 0.0
        runtime = os.environ.get('ELEVATOR_MONITOR_RUNTIME_ROOT')
        baseline_path = (Path(runtime) / 'data/doorway-baselines' /
                         (hashlib.sha256(self.elevator_id.encode()).hexdigest()[:20] + '.npz')) if runtime else None
        self.doorway_obstruction = DoorwayObstruction(baseline_path)
        self.failed_closure = FailedClosureEvidence()
        self._last_doorway_stats: Dict[str, Any] = {
            "configured": False,
            "valid": False,
            "active": False,
            "activity_ratio": 0.0,
            "reason": "not_processed",
        }

        self.state_machine = StateMachine(
            elevator_id=config.elevator_id,
            config=config.to_state_config(),
        )
        self.door_detector = AdaptiveDoorDetector(
            variance_threshold=config.door_variance_threshold,
            consecutive_frames=config.door_consecutive_frames,
        )
        self.motion_detector = MotionDetector(config=config.to_motion_config())
        self._motion_region_detectors: Dict[str, MotionDetector] = {}
        self.occupancy_detector = OccupancyDetector()
        self.ai_vision_detector = AIVisionDetector(config=config.to_ai_vision_config())
        self.evidence_consensus = EvidenceConsensus(EvidenceConsensusConfig(
            short_window_seconds=config.evidence_short_window_seconds,
            review_window_seconds=config.evidence_review_window_seconds,
            ai_result_max_age_seconds=config.ai_result_max_age_seconds,
        ))
        self.roi_manager = ROIManager()

        self._capture: Optional[cv2.VideoCapture] = None
        self._is_connected = False
        self._is_running = False
        self._thread: Optional[threading.Thread] = None
        self._runtime_log = RateLimitedPrinter()

        self._frame_buffer = queue.Queue(maxsize=2)
        self._frame_history = deque(maxlen=12)
        self._event_frame_history = deque(maxlen=max(8, int(
            max(1.0, config.event_recording_pre_seconds) * max(1.0, config.event_recording_fps) + 8
        )))
        self._event_recording_interval = 1.0 / max(1.0, float(config.event_recording_fps))
        self._last_event_recorded_at: Optional[datetime] = None
        self._latest_frame: Optional[np.ndarray] = None
        self._sample_lock = threading.RLock()
        self._preview_condition = threading.Condition(self._sample_lock)
        self.preview_cache = PreviewCache()
        self._frame_sequence = 0
        self._decision_sample = None
        self._active_decision_sample = None
        self._active_decision_thread = None
        self._latest_stats: Dict[str, Any] = {}
        self._last_people_score: Dict[str, Any] = {
            "detected": False,
            "confidence": 0.0,
            "features": {"reason": "not_processed"},
        }
        self._last_occupancy_score: Dict[str, Any] = {
            "state": "none",
            "detected": False,
            "confidence": 0.0,
            "reason": "not_processed",
            "features": {"reason": "not_processed"},
        }
        self._last_error: Optional[str] = None
        self._last_frame_at: Optional[datetime] = None
        self._read_failures = 0
        self._stream_state = "disconnected"
        self._first_frame_received = False
        self._reconnect_attempts = 0
        self._reconnect_counted_on_release = False
        self._frame_signature: Optional[bytes] = None
        self._frame_signature_changed_at: Optional[datetime] = None
        self._frame_repeat_started_at: Optional[datetime] = None
        self._frame_repeat_count = 0
        self._frozen_frame_suspected = False

        self._callbacks: Dict[str, List[Callable]] = {
            "on_frame": [],
            "on_state_change": [],
            "on_alarm": [],
            "on_door_block": [],
            "on_door_cycle": [],
            "on_notification": [],
            "on_stats": [],
        }

        self._stats = {
            "frames_processed": 0,
            "fps": 0,
            "last_update": None,
            "uptime": 0,
        }
        self._start_time: Optional[float] = None

        self.state_machine.register_callback("on_state_change", self._handle_state_change)
        self.state_machine.register_callback("on_alarm", self._handle_alarm)
        self.state_machine.register_callback("on_door_block", self._handle_door_block)
        self.state_machine.register_callback("on_door_cycle", self._handle_door_cycle)
        self.state_machine.register_callback("on_notification", self._handle_notification)

    def connect(self, rtsp_url: Optional[str] = None) -> bool:
        """Connect to the configured RTSP stream."""

        url = rtsp_url or self.config.rtsp_url
        if not url:
            self._last_error = "rtsp_url_missing"
            self._stream_state = "error"
            return False

        return self._open_capture(url)

    def _open_capture(self, url: str) -> bool:
        self.failed_closure.reset()
        self._stream_state = "connecting"
        self._first_frame_received = False
        self._latest_frame = None
        self._last_frame_at = None
        self._last_state_tick_at = None
        self._reset_frozen_frame_tracking()
        self._reset_frame_history()
        fallback_capture = None
        current_capture = None

        try:
            for backend, ffmpeg_options in self._build_capture_attempts(url):
                capture = self._create_capture(url, backend=backend, ffmpeg_options=ffmpeg_options)
                current_capture = capture
                if not capture or not capture.isOpened():
                    if capture:
                        capture.release()
                    continue

                self._apply_capture_tuning(capture)
                initial_frame = self._prime_initial_frame(capture, url)
                if initial_frame is not None:
                    if fallback_capture and fallback_capture is not capture:
                        fallback_capture.release()
                    self._capture = capture
                    self._set_frame_shape(capture, initial_frame)
                    self._is_connected = True
                    self._last_error = None
                    self._read_failures = 0
                    self._handle_frame_success(initial_frame)
                    return True

                if fallback_capture is None:
                    fallback_capture = capture
                else:
                    capture.release()

            if fallback_capture:
                self._capture = fallback_capture
                self._set_frame_shape(fallback_capture)
                self._is_connected = True
                self._last_error = None
                self._read_failures = 0
                self._stream_state = "waiting_for_frame"
                return True

            self._last_error = "rtsp_connect_failed"
            self._is_connected = False
            self._stream_state = "error"
            return False
        except Exception as exc:
            self._release_unowned_capture(current_capture)
            if fallback_capture is not current_capture:
                self._release_unowned_capture(fallback_capture)
            self._capture = None
            self._last_error = f"rtsp_connect_exception: {exc}"
            self._is_connected = False
            self._stream_state = "error"
            self._runtime_log.print(
                f"{self.elevator_id}:connect_failed",
                f"connect failed: {exc}",
                interval_seconds=30.0,
            )
            return False

    def _release_unowned_capture(self, capture) -> None:
        if not capture or capture is self._capture:
            return
        try:
            capture.release()
        except Exception:
            pass

    def _set_frame_shape(self, capture, frame: Optional[np.ndarray] = None) -> None:
        width, height = read_capture_size(capture, frame=frame)
        if width > 0 and height > 0:
            self.roi_manager.set_frame_shape(height, width)

    def _prime_initial_frame(self, capture, url: str) -> Optional[np.ndarray]:
        reader = getattr(capture, "read", None)
        if not callable(reader):
            return None

        attempts = self._get_startup_warmup_attempts(url)
        pause_seconds = self._get_startup_warmup_pause_seconds(url)
        for attempt in range(attempts):
            try:
                ret, frame = reader()
            except Exception:
                ret, frame = False, None

            if ret and frame is not None and getattr(frame, "size", 0):
                return frame

            if attempt < attempts - 1:
                time.sleep(pause_seconds)

        return None

    def _get_startup_warmup_attempts(self, url: str) -> int:
        vendor_hint = self._infer_capture_vendor_hint(url)
        if vendor_hint == "hikvision":
            return 6
        return 3

    def _get_startup_warmup_pause_seconds(self, url: str) -> float:
        vendor_hint = self._infer_capture_vendor_hint(url)
        if vendor_hint == "hikvision":
            return 0.15
        return 0.05

    def _infer_capture_vendor_hint(self, url: str) -> str:
        return normalize_capture_vendor_hint(
            url,
            explicit_vendor=str(getattr(self.config, "camera_vendor", "") or ""),
        )

    def _build_capture_attempts(self, url: str) -> list[tuple[Optional[int], str]]:
        return [
            (attempt.backend, attempt.ffmpeg_options)
            for attempt in build_capture_attempts(url, vendor_hint=self._infer_capture_vendor_hint(url))
        ]

    def _create_capture(self, url: str, backend: Optional[int], ffmpeg_options: str = ""):
        return create_video_capture(
            url,
            settings=self._capture_settings(),
            backend=backend,
            ffmpeg_options=ffmpeg_options,
        )

    def _build_capture_open_params(self) -> List[int]:
        return build_capture_open_params(self._capture_settings())

    def _apply_capture_tuning(self, capture) -> None:
        apply_capture_tuning(capture, self._capture_settings())

    def _capture_settings(self) -> CaptureSettings:
        return CaptureSettings.build(
            open_timeout_msec=self._capture_open_timeout_msec,
            read_timeout_msec=self._capture_read_timeout_msec,
            buffer_size=1,
        )

    def _release_capture(self):
        if self._capture:
            self._capture.release()
            self._capture = None

    def disconnect(self):
        """Disconnect the RTSP stream."""

        self.stop()
        self._release_capture()
        self._is_connected = False
        self._stream_state = "disconnected"
        self._reconnect_counted_on_release = False
        self._reset_frozen_frame_tracking()
        self._reset_frame_history()

    def is_connected(self) -> bool:
        self._ensure_freshness()
        return self._is_connected

    def start(self):
        """Start the monitor thread."""

        if not self._is_connected or self._is_running:
            return

        self._is_running = True
        self._last_process_at = None
        self._last_state_tick_at = None
        self._start_time = time.time()
        self._thread = threading.Thread(target=self._process_loop, daemon=True)
        self._thread.start()

    def stop(self):
        """Stop the monitor thread."""

        self._is_running = False
        with self._preview_condition:
            self._preview_condition.notify_all()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None
        self.ai_vision_detector.close()

    def is_running(self) -> bool:
        return self._is_running

    def _process_loop(self):
        """Main loop for RTSP read and dynamic frame sampling."""

        frame_count = 0
        last_fps_time = time.time()
        fps_counter = 0

        while self._is_running:
            self._ensure_freshness()
            if not self._capture or not self._capture.isOpened():
                self._attempt_reconnect()
                time.sleep(self._reconnect_delay_seconds)
                continue

            read_started = time.perf_counter()
            self._pipeline_timing.update(stage="capture", stage_started_at=time.time())
            ret, frame = self._read_capture_frame()
            self._pipeline_timing["capture_read_ms"] = round((time.perf_counter() - read_started) * 1000, 2)
            self._pipeline_timing.update(stage="idle", stage_started_at=time.time())
            if not ret:
                self._handle_read_failure()
                time.sleep(0.1)
                continue

            self._handle_frame_success(frame)
            frame_count += 1
            fps_counter += 1

            if self._should_pause_detection_for_stream_health():
                with self._sample_lock:
                    self._decision_sample = None
                self.failed_closure.reset()
                self.evidence_consensus.reset()
                self.ai_vision_detector.reset()
                self._process_state_frame(
                    is_door_open=False,
                    is_moving=False,
                    has_people=False,
                    occupancy_state="unknown",
                    door_state=DoorState.UNKNOWN.value,
                    evidence_valid=False,
                    occupancy_evidence_valid=False,
                    delta_seconds=0.0,
                )
                self._latest_stats = {
                    **self._latest_stats,
                    "stream": {
                        "paused_detection": True,
                        "reason": self._get_detection_pause_reason(),
                        "state": self._stream_state,
                    },
                }
                time.sleep(self._process_interval)
                continue

            now = time.time()
            if now - last_fps_time >= 1.0:
                self._stats["fps"] = fps_counter
                fps_counter = 0
                last_fps_time = now

            state_info = self.state_machine.get_status()
            current_state = state_info.get("state") if isinstance(state_info, dict) else None
            motion_mag = 0.0
            if self._latest_stats.get("motion"):
                motion_mag = float(self._latest_stats["motion"].get("flow_mag", 0.0) or 0.0)

            target_fps = self._get_target_fps(current_state, motion_mag)
            if not self._should_process(now, target_fps):
                continue

            # Keep a small skip only on high-frequency states so the time-gated
            # scheduler remains the primary load controller.
            if target_fps >= 5 and self._frame_skip > 0:
                if frame_count % (self._frame_skip + 1) != 0:
                    continue

            try:
                process_started = time.perf_counter()
                self._pipeline_timing.update(stage="processing", stage_started_at=time.time())
                self._process_frame(frame)
                self._pipeline_timing["process_frame_ms"] = round((time.perf_counter() - process_started) * 1000, 2)
                self._pipeline_timing.update(stage="idle", stage_started_at=time.time())
            except Exception as exc:
                self._last_error = f"frame_process_failed: {exc}"
                self._runtime_log.print(
                    f"{self.elevator_id}:process_frame_failed",
                    f"process frame failed: {exc}",
                    interval_seconds=30.0,
                )
                time.sleep(self._process_interval)
                continue
            self._stats["frames_processed"] += 1
            if self._start_time is not None:
                self._stats["uptime"] = int(time.time() - self._start_time)
            time.sleep(self._process_interval)

    def _read_capture_frame(self) -> tuple[bool, Optional[np.ndarray]]:
        if not self._capture:
            return False, None

        try:
            ret, frame = self._capture.read()
        except Exception as exc:
            self._runtime_log.print(
                f"{self.elevator_id}:read_frame_failed",
                f"read frame failed: {exc}",
                interval_seconds=30.0,
            )
            return False, None

        return bool(ret), frame

    def _get_detection_pause_reason(self) -> str:
        if self._frozen_frame_suspected or self._stream_state == "frozen_suspected":
            return "frozen_frame_suspected"
        if self._stream_state in {"reconnecting", "stale", "error", "waiting_for_frame"}:
            return self._stream_state
        return ""

    def _should_pause_detection_for_stream_health(self) -> bool:
        return bool(self._get_detection_pause_reason())

    def _get_door_cycle_suppression_reason(self) -> str:
        detection_pause_reason = self._get_detection_pause_reason()
        if detection_pause_reason:
            return detection_pause_reason
        if not self._is_connected or not self._first_frame_received:
            return "stream_not_ready"
        if self._stream_state != "streaming":
            return self._stream_state or "stream_not_streaming"
        if int(self._stats.get("fps", 0) or 0) <= 0:
            return "fps_not_ready"
        return ""

    def _should_suppress_door_cycle_for_stream_health(self) -> bool:
        return bool(self._get_door_cycle_suppression_reason())

    def _process_frame(self, frame: np.ndarray):
        self._active_decision_thread = threading.get_ident()
        try:
            return self._process_frame_impl(frame)
        finally:
            self._active_decision_sample = None
            self._active_decision_thread = None

    def _process_frame_impl(self, frame: np.ndarray):
        """Process one frame, pausing every alarm timer on invalid door evidence."""
        delta_seconds = self._get_elapsed_state_seconds()
        processing_gap = delta_seconds > max(3.0, float(self.config.ai_result_max_age_seconds))
        self._pipeline_timing.update(
            frame_interval_seconds=round(delta_seconds, 4), processing_gap=processing_gap,
        )
        if processing_gap:
            # Keep source-image validation strict. A recovered high confidence
            # frame must rebuild consensus, but a short pipeline stall may pause
            # a prior candidate without erasing already observed elapsed time.
            self.evidence_consensus.reset()
        if frame is None or frame.size == 0:
            self._reset_running_evidence()
            self.evidence_consensus.reset()
            self.ai_vision_detector.reset()
            self.occupancy_detector.observe_door_state(
                DoorState.UNKNOWN.value,
                evidence_valid=False,
                delta_seconds=delta_seconds,
            )
            self._process_state_frame(
                is_door_open=False,
                is_moving=False,
                has_people=False,
                occupancy_state="unknown",
                door_state=DoorState.UNKNOWN.value,
                evidence_valid=False,
                occupancy_evidence_valid=False,
                delta_seconds=delta_seconds,
            )
            self._publish_evidence_paused_stats(DoorState.UNKNOWN.value, "frame_empty", None)
            return
        door_roi = self.roi_manager.get_door_roi()
        door_evidence_reason = ""
        legacy_detector_override = "detect" in getattr(self.door_detector, "__dict__", {})
        if door_roi is None and not legacy_detector_override:
            door_detection = None
            door_state = DoorState.UNKNOWN.value
            is_door_open = False
            door_signal_valid = False
            door_evidence_valid = False
            door_evidence_reason = "door_roi_missing"
        else:
            if door_roi is not None:
                next_roi = DoorROI(door_roi.x, door_roi.y, door_roi.width, door_roi.height)
                if self.door_detector.roi != next_roi:
                    self.door_detector.set_roi(next_roi)
            if legacy_detector_override:
                is_open, variance = self.door_detector.detect(frame)
                door_detection = DoorDetection(
                    DoorState.OPEN if is_open else DoorState.CLOSED,
                    float(variance),
                )
            else:
                custom_detect_state = "detect_state" in getattr(self.door_detector, "__dict__", {})
                if isinstance(self.door_detector, AdaptiveDoorDetector) and not custom_detect_state:
                    door_detection = self.door_detector.detect_state(
                        frame,
                        person_occluding_door=self._is_person_occluding_door(door_roi),
                        delta_seconds=delta_seconds,
                    )
                else:
                    door_detection = self.door_detector.detect_state(frame)
            door_state = door_detection.state.value
            is_door_open = door_detection.is_open
            door_signal_valid = bool(
                door_detection.evidence_valid
                and not self._should_pause_detection_for_stream_health()
            )
            door_evidence_valid = bool(
                door_signal_valid
                and door_detection.state in {DoorState.OPEN, DoorState.CLOSED}
            )
            if not door_evidence_valid:
                door_evidence_reason = door_detection.reason or f"door_{door_state}"

        if not legacy_detector_override:
            self.occupancy_detector.observe_door_state(
                door_state,
                evidence_valid=door_evidence_valid,
                delta_seconds=delta_seconds,
            )
        hard_invalid_door_evidence = bool(
            door_detection is None
            or not door_signal_valid
            or self._should_pause_detection_for_stream_health()
        )
        if hard_invalid_door_evidence:
            self._reset_running_evidence()
            self.failed_closure.reset()
            self.evidence_consensus.reset()
            self.ai_vision_detector.reset()
            self._process_state_frame(
                is_door_open=is_door_open,
                is_moving=False,
                has_people=False,
                occupancy_state="unknown",
                door_state=door_state,
                evidence_valid=False,
                occupancy_evidence_valid=False,
                door_cycle_evidence_valid=False,
                delta_seconds=delta_seconds,
            )
            self._publish_evidence_paused_stats(door_state, door_evidence_reason, door_detection)
            return

        mask = self._build_motion_mask(frame.shape[:2])
        self.motion_detector.set_mask(mask)
        raw_is_moving, motion_stats = self.motion_detector.detect(frame)
        region_motion = self._detect_motion_regions(frame)
        if region_motion["configured"]:
            raw_is_moving = bool(region_motion["is_running"])
            motion_stats = {**motion_stats, "regions": region_motion, "fusion_source": "motion_regions"}
        occupancy_score = self._score_people(frame, delta_seconds=delta_seconds)
        scene_health = self._assess_scene_health(frame)
        # Calibration and direct algorithm inspection can process degraded
        # synthetic frames. Once a stream is live, degraded imagery is not
        # accepted as safety evidence and all alarm clocks are paused.
        stream_is_live = self._is_running or self._first_frame_received
        scene_safety_valid = scene_health["level"] == "healthy" or not stream_is_live
        occupancy_evidence_valid = (
            str(occupancy_score.get("state") or "").lower() != "unknown"
            and scene_safety_valid
        )
        consensus = self.evidence_consensus.update(
            occupancy_score,
            # A transitional door observation doesn't disprove a visible
            # person. Door evidence still independently pauses the alarm clock.
            evidence_valid=occupancy_evidence_valid and door_state != DoorState.OPEN.value,
        )
        if not scene_safety_valid:
            self._reset_running_evidence()
            self.failed_closure.reset()
            self.ai_vision_detector.reset()
            self._process_state_frame(
                is_door_open=is_door_open,
                is_moving=False,
                has_people=False,
                occupancy_state="unknown",
                door_state=door_state,
                evidence_valid=False,
                occupancy_evidence_valid=False,
                door_cycle_evidence_valid=False,
                delta_seconds=delta_seconds,
            )
            self._publish_evidence_paused_stats(door_state, scene_health["reason"], door_detection)
            self._latest_stats["scene_health"] = scene_health
            self._latest_stats["evidence_consensus"] = consensus
            return
        doorway_stats = self._detect_doorway_activity(
            frame,
            is_door_open=is_door_open,
            delta_seconds=0.0 if processing_gap else delta_seconds,
        )
        door_block_suppressed = self._should_suppress_door_block(
            is_door_open=is_door_open,
            occupancy_score=occupancy_score,
            motion_stats=motion_stats,
            doorway_stats=doorway_stats,
            delta_seconds=delta_seconds,
        )
        closure_evidence = self.failed_closure.update(
            door_state, valid=door_signal_valid and not processing_gap,
            traffic=bool(doorway_stats.get('active')),
            delta=delta_seconds, threshold=self.config.door_block_time,
        )
        if bool(doorway_stats.get("stationary_target")):
            door_block_confirmed = True
            door_block_reason = "visible_stationary_target"
        elif is_door_open and not door_block_suppressed and self._is_person_blocking_doorway():
            door_block_confirmed = True
            door_block_reason = "person_in_doorway"
        elif (
            is_door_open
            and door_state == DoorState.OPEN.value
            and not door_block_suppressed
            and int(closure_evidence.get("failed_closure_count", 0) or 0) == 0
            and self.state_machine.context.door_timer >= self.config.door_block_time
        ):
            door_block_confirmed = True
            door_block_reason = "prolonged_door_open"
        else:
            door_block_confirmed = False
            door_block_reason = "visible_stationary_target"
        door_cycle_suppressed = self._should_suppress_door_cycle_for_stream_health()
        occupancy_held = bool(consensus.get('held'))
        has_people = (bool(consensus["confirmed"]) and occupancy_score.get("state") == "person") or occupancy_held
        safety_occupancy_state = (
            "unknown" if not occupancy_evidence_valid else
            "person" if has_people else
            "none" if consensus.get("empty_confirmed") else "uncertain"
        )
        people_score = {
            **(self._last_people_score or self._empty_people_score("not_processed")),
            "detected": has_people,
            "confidence": occupancy_score.get("confidence", 0.0),
            "features": occupancy_score.get("features", {}),
        }
        floor_display_stats = self._detect_floor_display_signal(frame, delta_seconds)
        cabin_running = self._fuse_motion_signal(
            raw_is_moving=raw_is_moving,
            motion_stats=motion_stats,
            floor_display_stats=floor_display_stats,
            is_door_open=is_door_open,
        )
        motion_stats = {**motion_stats, "is_running_raw": raw_is_moving, "is_running": cabin_running,
                        'person_activity': bool(raw_is_moving), 'running_evidence': dict(self._running_evidence)}

        with self._sample_lock:
            sample_meta = dict(frame_id=self._frame_sequence, captured_at=(self._last_frame_at or datetime.now()).isoformat(),
                               processed_at=datetime.now().isoformat(), clock_source='server_capture_time')
        # Freeze the decision inputs before state-machine callbacks fire. Reading
        # _latest_stats here would return the previous processed frame.
        decision_frame = frame.copy()
        self._active_decision_sample = dict(**sample_meta, frame=decision_frame, stats=dict(
            sample=sample_meta, door=dict(state=door_state, is_open=is_door_open, evidence_valid=door_evidence_valid,
                variance=float(door_detection.variance)), motion=motion_stats, occupancy=copy.deepcopy(occupancy_score),
            evidence_consensus=copy.deepcopy(consensus), doorway=copy.deepcopy(doorway_stats),
            failed_closure=copy.deepcopy(closure_evidence)))
        if closure_evidence['alert']:
            self._emit('on_door_block', context=self.state_machine.context,
                       obstruction_reason='repeated_failed_closure', obstruction_evidence=closure_evidence)

        self._process_state_frame(
            is_door_open=is_door_open,
            is_moving=raw_is_moving,
            cabin_running=cabin_running,
            occupancy_held=occupancy_held,
            door_delta_seconds=0.0 if processing_gap else delta_seconds,
            has_people=has_people,
            occupancy_state=safety_occupancy_state,
            door_block_suppressed=door_block_suppressed,
            door_block_confirmed=door_block_confirmed,
            door_block_reason=door_block_reason,
            door_cycle_suppressed=door_cycle_suppressed,
            door_cycle_evidence_valid=bool(door_signal_valid),
            door_state=door_state,
            evidence_valid=door_evidence_valid,
            occupancy_evidence_valid=occupancy_evidence_valid and not processing_gap,
            occupancy_recovery_allowed=(
                door_evidence_valid and door_state == DoorState.CLOSED.value
                and scene_safety_valid and self.config.ai_vision_enabled
                and str((occupancy_score.get("ai") or {}).get("status")) in {"inferred", "not_started", "reset"}
            ),
            delta_seconds=delta_seconds if processing_gap or not occupancy_evidence_valid
                else min(delta_seconds, 1.0),
        )
        door_status = self.door_detector.get_status()
        door_stats = {
            "is_open": is_door_open,
            "state": door_state,
            "evidence_valid": door_evidence_valid,
            "evidence_reason": door_evidence_reason,
            "variance": round(float(door_detection.variance), 2),
            "edge_ratio": round(float(door_detection.edge_ratio), 4),
            "threshold": self.door_detector.variance_threshold,
            "close_threshold": door_status.get("close_threshold"),
            "consecutive_open": door_status.get("consecutive_open", 0),
            "consecutive_closed": door_status.get("consecutive_closed", 0),
            "template_similarity": getattr(door_detection, "template_similarity", None),
            "occlusion_held": bool(getattr(door_detection, "occlusion_held", False)),
            "closed_reference_configured": bool(door_status.get("closed_reference_configured", False)),
            'hysteresis_band': door_status.get('hysteresis_band'),
            'variance_evidence': door_status.get('variance_evidence'),
            "block_suppressed": door_block_suppressed,
            "block_confirmed": door_block_confirmed,
            "block_suppression_reason": self._last_door_block_suppression_reason,
            "cycle_suppressed": door_cycle_suppressed,
            "cycle_suppression_reason": self._get_door_cycle_suppression_reason(),
            "roi": door_status.get("roi"),
        }
        door_stats["calibration"] = self.door_detector.get_calibration_status()
        self._latest_stats = {
            'sample': sample_meta,
            "pipeline_timing": dict(self._pipeline_timing),
            "door": door_stats,
            "motion": motion_stats,
            "people": people_score,
            "occupancy": occupancy_score,
            "evidence_consensus": consensus,
            "scene_health": scene_health,
            "occupancy_baseline": self.occupancy_detector.get_baseline_status(),
            "doorway": doorway_stats,
            "failed_closure": closure_evidence,
            "floor_display": floor_display_stats,
            "state": self.state_machine.get_status(),
        }
        with self._sample_lock:
            self._decision_sample = dict(**sample_meta, frame=decision_frame, stats=copy.deepcopy(self._latest_stats))
        self._emit("on_frame", frame=frame, stats=self._latest_stats)
        self._emit("on_stats", stats=self._latest_stats)

    def _publish_evidence_paused_stats(self, door_state: str, reason: str, door_detection):
        with self._sample_lock:
            self._decision_sample = None
        door_status = self.door_detector.get_status()
        self._latest_stats = {
            "door": {
                "is_open": bool(door_detection and door_detection.is_open),
                "state": door_state,
                "evidence_valid": False,
                "evidence_reason": reason,
                "variance": round(float(getattr(door_detection, "variance", 0.0) or 0.0), 2),
                "edge_ratio": round(float(getattr(door_detection, "edge_ratio", 0.0) or 0.0), 4),
                "threshold": self.door_detector.variance_threshold,
                "close_threshold": door_status.get("close_threshold"),
                "roi": door_status.get("roi"),
            },
            "people": self._empty_people_score("evidence_paused"),
            "occupancy": {"state": "unknown", "detected": False, "confidence": 0.0, "reason": "evidence_paused", "features": {"reason": "evidence_paused"}},
            "occupancy_baseline": self.occupancy_detector.get_baseline_status(),
            "doorway": self._last_doorway_stats,
            "stream": {"paused_detection": True, "reason": reason, "state": self._stream_state},
            "state": self.state_machine.get_status(),
        }
        self._emit("on_frame", frame=self._latest_frame, stats=self._latest_stats)
        self._emit("on_stats", stats=self._latest_stats)

    def _get_elapsed_state_seconds(self) -> float:
        now = time.monotonic()
        if self._last_state_tick_at is None:
            self._last_state_tick_at = now
            return 1.0

        elapsed = max(0.0, now - self._last_state_tick_at)
        self._last_state_tick_at = now
        return round(elapsed, 4)

    def _build_motion_mask(self, frame_shape: tuple[int, int]) -> np.ndarray:
        mask = self.roi_manager.generate_mask(frame_shape)
        detection_roi = self.roi_manager.get_detection_roi()
        if not detection_roi:
            return mask

        h, w = frame_shape
        x1 = max(0, detection_roi.x)
        y1 = max(0, detection_roi.y)
        x2 = min(w, detection_roi.x + detection_roi.width)
        y2 = min(h, detection_roi.y + detection_roi.height)
        if x2 > x1 and y2 > y1:
            mask[y1:y2, x1:x2] = 0
        return mask

    def _assess_scene_health(self, frame: np.ndarray) -> Dict[str, Any]:
        if frame is None or frame.size == 0:
            return {"level": "unavailable", "reason": "frame_empty", "mean": 0.0, "std": 0.0}
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mean = float(np.mean(gray))
        std = float(np.std(gray))
        if self._should_pause_detection_for_stream_health():
            return {"level": "unavailable", "reason": self._get_detection_pause_reason(), "mean": round(mean, 2), "std": round(std, 2)}
        extreme_exposure = (mean <= 5.0 or mean >= 250.0) and std <= 5.0
        if extreme_exposure:
            reason = "frame_blackout" if mean <= 5.0 else "frame_overexposed"
            # A live stream with a full-frame blackout/overexposure is not
            # usable evidence. Direct utility calls before a stream starts stay
            # degraded so calibration and synthetic-frame checks can proceed.
            if self._is_running or self._first_frame_received:
                return {"level": "unavailable", "reason": reason, "mean": round(mean, 2), "std": round(std, 2)}
            return {"level": "degraded", "reason": reason, "mean": round(mean, 2), "std": round(std, 2)}
        if mean <= 12.0 or mean >= 245.0:
            reason = "frame_underexposed" if mean <= 12.0 else "frame_bright"
            return {"level": "degraded", "reason": reason, "mean": round(mean, 2), "std": round(std, 2)}
        return {"level": "healthy", "reason": "", "mean": round(mean, 2), "std": round(std, 2)}

    def _is_person_blocking_doorway(self) -> bool:
        target_roi = self.roi_manager.get_doorway_roi() or self.roi_manager.get_door_roi()
        if target_roi is None or target_roi.width <= 0 or target_roi.height <= 0:
            return False
        ai = self.ai_vision_detector.get_latest_result()
        if not isinstance(ai, dict) or ai.get("status") != "inferred":
            return False
        if ai_observation_time(ai, self.config.ai_result_max_age_seconds) is None:
            return False

        ai_roi = ai.get("roi") or {}
        offset_x = float(ai_roi.get("x", 0) or 0)
        offset_y = float(ai_roi.get("y", 0) or 0)
        person_ids = set(self.ai_vision_detector.config.person_class_ids)
        confirm_threshold = float(self.config.ai_vision_person_confirm_threshold)
        dx1, dy1 = float(target_roi.x), float(target_roi.y)
        dx2, dy2 = dx1 + float(target_roi.width), dy1 + float(target_roi.height)

        for det in ai.get("detections") or []:
            if not isinstance(det, dict):
                continue
            if int(det.get("class_id", -1)) not in person_ids:
                continue
            if float(det.get("confidence", 0.0) or 0.0) < confirm_threshold:
                continue
            box = det.get("box") or {}
            px1 = offset_x + float(box.get("x", 0.0) or 0.0)
            py1 = offset_y + float(box.get("y", 0.0) or 0.0)
            pw = max(0.0, float(box.get("width", 0.0) or 0.0))
            ph = max(0.0, float(box.get("height", 0.0) or 0.0))
            ix1 = max(dx1, px1)
            iy1 = max(dy1, py1)
            ix2 = min(dx2, px1 + pw)
            iy2 = min(dy2, py1 + ph)
            if ix2 > ix1 and iy2 > iy1:
                return True
        return False

    def _is_person_occluding_door(self, door_roi: Optional[ROI]) -> bool:
        if door_roi is None or door_roi.width <= 0 or door_roi.height <= 0:
            return False
        ai = (self._last_occupancy_score or {}).get("ai")
        if not isinstance(ai, dict):
            return False
        if ai_observation_time(ai, self.config.ai_result_max_age_seconds) is None:
            return False
        ai_roi = ai.get("roi") or {}
        offset_x = float(ai_roi.get("x", 0) or 0)
        offset_y = float(ai_roi.get("y", 0) or 0)
        person_ids = set(self.ai_vision_detector.config.person_class_ids)
        confirm_threshold = float(self.config.ai_vision_person_confirm_threshold)
        door_area = float(max(1, door_roi.width * door_roi.height))
        dx1, dy1 = float(door_roi.x), float(door_roi.y)
        dx2, dy2 = dx1 + float(door_roi.width), dy1 + float(door_roi.height)

        for det in ai.get("detections") or []:
            if not isinstance(det, dict):
                continue
            if int(det.get("class_id", -1)) not in person_ids:
                continue
            if float(det.get("confidence", 0.0) or 0.0) < confirm_threshold:
                continue
            box = det.get("box") or {}
            px1 = offset_x + float(box.get("x", 0.0) or 0.0)
            py1 = offset_y + float(box.get("y", 0.0) or 0.0)
            pw = max(0.0, float(box.get("width", 0.0) or 0.0))
            ph = max(0.0, float(box.get("height", 0.0) or 0.0))
            ix1 = max(dx1, px1)
            iy1 = max(dy1, py1)
            ix2 = min(dx2, px1 + pw)
            iy2 = min(dy2, py1 + ph)
            if ix2 > ix1 and iy2 > iy1:
                overlap_ratio = ((ix2 - ix1) * (iy2 - iy1)) / door_area
                if overlap_ratio >= 0.25:
                    return True
        return False

    def capture_closed_door_reference(self, frames: List[np.ndarray]) -> Dict[str, Any]:
        door_roi = self.roi_manager.get_door_roi()
        if door_roi is not None:
            next_roi = DoorROI(door_roi.x, door_roi.y, door_roi.width, door_roi.height)
            if self.door_detector.roi != next_roi:
                self.door_detector.set_roi(next_roi)
        if hasattr(self.door_detector, "capture_closed_reference"):
            return self.door_detector.capture_closed_reference(frames)
        return {"verified": False, "reason": "unsupported_door_detector"}

    def _detect_floor_display_signal(self, frame: np.ndarray, delta_seconds: float) -> Dict[str, Any]:
        floor_display_rois = self.roi_manager.get_rois_by_type("floor_display")
        floor_display_roi = floor_display_rois[0] if floor_display_rois else None
        if not floor_display_roi:
            self._floor_display_recent_change_seconds = 0.0
            self._floor_display_stable_seconds = 0.0
            self._floor_display_patch = None
            return {
                "configured": False,
                "visible": False,
                "changed": False,
                "changed_recently": False,
                "stable_seconds": 0.0,
                "stable_stop_seconds": self._floor_display_stable_stop_seconds,
                "diff_score": 0.0,
            }

        x1, y1 = max(0, floor_display_roi.x), max(0, floor_display_roi.y)
        x2 = min(frame.shape[1], floor_display_roi.x + floor_display_roi.width)
        y2 = min(frame.shape[0], floor_display_roi.y + floor_display_roi.height)
        if x2 <= x1 or y2 <= y1:
            return {
                "configured": True,
                "visible": False,
                "changed": False,
                "changed_recently": False,
                "stable_seconds": 0.0,
                "stable_stop_seconds": self._floor_display_stable_stop_seconds,
                "diff_score": 0.0,
            }

        roi_frame = frame[y1:y2, x1:x2]
        gray = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2GRAY)
        normalized = cv2.resize(gray, (24, 24), interpolation=cv2.INTER_AREA)
        mean_intensity = float(np.mean(normalized))
        std_intensity = float(np.std(normalized))
        visible = bool(mean_intensity >= 12.0 or std_intensity >= 8.0)
        # Evaluate original pixels before resizing; upscaling cannot manufacture
        # readable digits. This is a quality warning, never an OCR claim.
        roi_h, roi_w = gray.shape
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        quality_reason = ('unusable' if std_intensity < 3 else 'too_small' if min(roi_h, roi_w) < 12
                          else 'low_detail' if sharpness < 10 else 'requires_visual_check')
        floor_quality = dict(width=roi_w, height=roi_h, source_width=frame.shape[1], source_height=frame.shape[0],
            sharpness=round(sharpness, 2), contrast=round(std_intensity, 2), assessment=quality_reason,
            digit_ocr_available=False, backend='pixel_change_not_digit_ocr')

        diff_score = 0.0
        changed = False
        if self._floor_display_patch is not None:
            diff_score = float(np.mean(cv2.absdiff(self._floor_display_patch, normalized)) / 255.0)
            changed = diff_score >= self._floor_display_change_threshold

        if changed:
            self._floor_display_stable_seconds = 0.0
            self._floor_display_recent_change_seconds = self._floor_display_recent_window_seconds
        else:
            self._floor_display_stable_seconds = (
                self._floor_display_stable_seconds + delta_seconds if visible else 0.0
            )
            self._floor_display_recent_change_seconds = max(
                0.0,
                self._floor_display_recent_change_seconds - delta_seconds,
            )

        self._floor_display_patch = normalized
        return {
            "configured": True,
            "visible": visible,
            "changed": changed,
            "changed_recently": bool(changed or self._floor_display_recent_change_seconds > 0.0),
            "stable_seconds": round(self._floor_display_stable_seconds, 2),
            "stable_stop_seconds": self._floor_display_stable_stop_seconds,
            "diff_score": round(diff_score, 4),
            'quality': floor_quality,
            'roi': dict(x=x1,y=y1,width=x2-x1,height=y2-y1),
        }

    def _detect_motion_regions(self, frame: np.ndarray) -> Dict[str, Any]:
        """Fuse independently tracked motion regions for one elevator camera."""
        regions = self.roi_manager.get_motion_rois()
        if not regions:
            self._motion_region_detectors.clear()
            return {"configured": False, "is_running": False, "active_count": 0, "regions": []}

        active_ids = set()
        region_stats = []
        for roi in regions:
            key = str(roi.id)
            active_ids.add(key)
            detector = self._motion_region_detectors.get(key)
            if detector is None:
                detector = MotionDetector(config=self.config.to_motion_config())
                self._motion_region_detectors[key] = detector
            x1, y1 = max(0, roi.x), max(0, roi.y)
            x2 = min(frame.shape[1], roi.x + roi.width)
            y2 = min(frame.shape[0], roi.y + roi.height)
            if x2 <= x1 or y2 <= y1:
                region_stats.append({"id": key, "name": roi.name, "valid": False, "is_running": False})
                continue
            running, stats = detector.detect(frame[y1:y2, x1:x2])
            region_stats.append({
                "id": key,
                "name": roi.name,
                "valid": True,
                "is_running": bool(running),
                "flow_mag": stats.get("flow_mag", 0.0),
                "flow_angle": stats.get("flow_angle"),
                "confidence": stats.get("confidence", 0.0),
                "roi": roi.to_dict(),
            })
        for key in list(self._motion_region_detectors):
            if key not in active_ids:
                self._motion_region_detectors.pop(key, None)

        active_count = sum(1 for item in region_stats if item.get("is_running"))
        required = min(max(1, int(self.config.motion_region_min_active_count)), max(1, len(region_stats)))
        return {
            "configured": True,
            "is_running": active_count >= required,
            "active_count": active_count,
            "required_active_count": required,
            "regions": region_stats,
        }

    def _fuse_motion_signal(
        self,
        raw_is_moving: bool,
        motion_stats: Dict[str, Any],
        floor_display_stats: Dict[str, Any],
        is_door_open: bool,
    ) -> bool:
        now = time.time()
        delta = max(0.0, now - self._last_running_frame_at) if self._last_running_frame_at is not None else 0.0
        self._last_running_frame_at = now
        # Use the source cadence during offline replay as well as live capture.
        delta = float(self._pipeline_timing.get('frame_interval_seconds', delta))
        if is_door_open or delta > 3.0:
            self._reset_running_evidence()
            self._running_evidence['reason'] = 'door_opened' if is_door_open else 'processing_gap'
            return False
        delta = max(0.0, delta)
        if floor_display_stats.get('visible') and floor_display_stats.get('changed'):
            self._floor_change_events.append((now, delta))
        while self._floor_change_events and now - self._floor_change_events[0][0] > 4.0:
            self._floor_change_events.popleft()
        # One flash or a single digit transition cannot reset a 90s candidate.
        floor_running = bool(floor_display_stats.get('visible')
                             and len(self._floor_change_events) >= 2
                             and sum(item[1] for item in self._floor_change_events) >= 2.0
                             and floor_display_stats.get('changed_recently'))
        regions = (motion_stats.get('regions') or {}).get('regions') or []
        person_boxes = ((self._last_occupancy_score.get('ai') or {}).get('detections') or [])
        ai_roi = (self._last_occupancy_score.get('ai') or {}).get('roi') or {}
        eligible = []
        rejected = dict(invalid=0, inactive=0, person_overlap=0, direction_missing=0, low_confidence=0)
        for region in regions:
            roi = region.get('roi') or {}
            occluded = False
            for person in person_boxes:
                if person.get('class_id') != 0:
                    continue
                box = person.get('box') or {}
                px = box.get('x', 0) + ai_roi.get('x', 0)
                py = box.get('y', 0) + ai_roi.get('y', 0)
                if (max(roi.get('x', 0), px) < min(roi.get('x', 0)+roi.get('width', 0), px+box.get('width', 0))
                        and max(roi.get('y', 0), py) < min(roi.get('y', 0)+roi.get('height', 0), py+box.get('height', 0))):
                    occluded = True
            rejection = ('invalid' if not region.get('valid') else 'inactive' if not region.get('is_running')
                         else 'person_overlap' if occluded else 'direction_missing' if region.get('flow_angle') is None
                         else 'low_confidence' if float(region.get('confidence',0)) < .6 else None)
            if rejection:
                rejected[rejection] += 1
            else:
                eligible.append(region)
        angles = [float(item['flow_angle']) for item in eligible]
        coherence = (math.hypot(sum(math.cos(a) for a in angles), sum(math.sin(a) for a in angles)) / len(angles)
                     if angles else 0.0)
        # Interior fixtures move with the camera: optical flow there is only
        # corroboration, never sufficient proof of elevator travel by itself.
        structural_support = len(eligible) >= max(2, self.config.motion_region_min_active_count) and coherence >= .85
        candidate = floor_running
        self._running_candidate_seconds = self._running_candidate_seconds + delta if candidate else 0.0
        confirmed = candidate and self._running_candidate_seconds >= 2.0
        self._running_evidence = dict(confirmed=confirmed, source='floor_display_temporal' if candidate else 'unavailable',
            reason='cabin_running_confirmed' if confirmed else 'running_confirmation_pending' if candidate else 'no_reliable_running_evidence',
            candidate_seconds=round(self._running_candidate_seconds, 3), structural_support=structural_support,
            eligible_region_count=len(eligible), direction_coherence=round(coherence, 3),
            configured_region_count=len(regions), rejected_regions=rejected,
            region_status='not_configured' if not regions else 'eligible' if eligible else 'no_qualified_regions',
            backend='pixel_change_not_digit_ocr', digit_ocr_available=False,
            floor_quality=copy.deepcopy(floor_display_stats.get('quality') or {}),
            configured=bool(floor_display_stats.get('configured')), person_activity=bool(raw_is_moving))
        return bool(confirmed)

    def _reset_running_evidence(self):
        self._running_candidate_seconds = 0.0
        self._floor_change_events.clear()
        self._last_running_frame_at = None
        self._running_evidence = dict(confirmed=False, source='unavailable', reason='evidence_reset')

    def _detect_doorway_activity(
        self,
        frame: np.ndarray,
        *,
        is_door_open: bool,
        delta_seconds: float = 1.0,
    ) -> Dict[str, Any]:
        self._last_doorway_stats = self.doorway_obstruction.update(
            frame, self.roi_manager.get_doorway_roi(), is_open=is_door_open, delta=delta_seconds,
        )
        return self._last_doorway_stats

    def capture_empty_doorway(self, frames):
        return self.doorway_obstruction.capture_empty(frames, self.roi_manager.get_doorway_roi())

    def capture_verified_empty_doorway(self):
        if not self.is_running() or not self._is_frame_fresh():
            raise ValueError('fresh_monitor_frame_required')
        if self.door_detector.get_status().get('state') != 'open':
            raise ValueError('door_must_be_open')
        roi = self.roi_manager.get_doorway_roi()
        if roi is None:
            raise ValueError('doorway_roi_missing')
        geometry = (roi.x, roi.y, roi.width, roi.height)
        frames, markers = [], set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and len(frames) < 6:
            frame = self.get_latest_frame()
            stamp = self._last_frame_at
            current = self.roi_manager.get_doorway_roi()
            if (not self._is_frame_fresh() or self._should_pause_detection_for_stream_health()
                    or self.door_detector.get_status().get('state') != 'open'
                    or current is None or geometry != (current.x, current.y, current.width, current.height)):
                raise ValueError('door_or_video_changed_during_capture')
            if frame is not None and stamp not in markers:
                if self._assess_scene_health(frame)['level'] != 'healthy':
                    raise ValueError('scene_not_healthy')
                frames.append(frame.copy())
                markers.add(stamp)
            time.sleep(.35)
        result = self.capture_empty_doorway(frames)
        self.state_machine.context.door_timer = 0
        self.state_machine.context.door_block_quiet_timer = 0
        return result

    def _should_suppress_door_block(
        self,
        *,
        is_door_open: bool,
        occupancy_score: Dict[str, Any],
        motion_stats: Dict[str, Any],
        doorway_stats: Optional[Dict[str, Any]] = None,
        delta_seconds: float = 1.0,
    ) -> bool:
        if not is_door_open:
            self._door_block_suppression_grace_remaining = 0.0
            self._last_door_block_suppression_reason = ""
            return False

        live_reason = self._get_live_door_block_suppression_reason(
            occupancy_score=occupancy_score,
            motion_stats=motion_stats,
            doorway_stats=doorway_stats,
        )
        if live_reason:
            self._door_block_suppression_grace_remaining = self._door_block_suppression_grace_seconds
            self._last_door_block_suppression_reason = live_reason
            return True

        if self._door_block_suppression_grace_remaining > 0.0:
            elapsed = max(0.0, float(delta_seconds or 0.0))
            self._door_block_suppression_grace_remaining = max(
                0.0,
                self._door_block_suppression_grace_remaining - elapsed,
            )
            self._last_door_block_suppression_reason = "recent_passenger_flow"
            return True

        self._last_door_block_suppression_reason = ""
        return False

    def _get_live_door_block_suppression_reason(
        self,
        *,
        occupancy_score: Dict[str, Any],
        motion_stats: Dict[str, Any],
        doorway_stats: Optional[Dict[str, Any]] = None,
    ) -> str:
        doorway_stats = doorway_stats or {}
        if doorway_stats.get("configured") and doorway_stats.get("valid"):
            return "doorway_crossing" if doorway_stats.get("active") else ""
        return ""

    def _resolve_door_block_suppression_grace_seconds(self) -> float:
        configured = float(getattr(self.config, "door_block_flow_grace_seconds", 0.0) or 0.0)
        quiet_time = float(getattr(self.config, "door_block_quiet_time", 0.0) or 0.0)
        return max(3.0, quiet_time * 2.0, configured)

    def _get_target_fps(self, state: Optional[str], motion_mag: float) -> int:
        fast_states = {
            "RUNNING",
            "SUSPECT",
            "ALARM",
            "OPEN",
            "OPENED",
            "CLOSING",
            "CLOSED",
        }
        if state in fast_states:
            return 8
        if state == "IDLE":
            return 4 if motion_mag >= self._motion_fps_threshold else 2
        return 2

    def _should_process(self, now: float, target_fps: int) -> bool:
        if target_fps <= 0:
            return False

        interval = 1.0 / float(target_fps)
        if self._last_process_at is None or (now - self._last_process_at) >= interval:
            self._last_process_at = now
            return True
        return False

    def _get_last_frame_age_seconds(self) -> Optional[float]:
        if not self._last_frame_at:
            return None

        return max(0.0, (datetime.now() - self._last_frame_at).total_seconds())

    def _is_frame_fresh(self) -> bool:
        if self._latest_frame is None:
            return False

        age_seconds = self._get_last_frame_age_seconds()
        return age_seconds is not None and age_seconds <= self._stale_after_seconds

    def _ensure_freshness(self):
        age_seconds = self._get_last_frame_age_seconds()
        if age_seconds is None:
            return

        if age_seconds > self._stale_after_seconds and self._is_running:
            self._is_connected = False
            if not self._last_error:
                self._last_error = "frame_stale"
            if self._stream_state not in {"reconnecting", "error"}:
                self._stream_state = "stale"

    def _is_effectively_online(self) -> bool:
        self._ensure_freshness()
        return bool(
            self._is_running
            and self._is_connected
            and self._stream_state in {"streaming", "frozen_suspected"}
            and self._is_frame_fresh()
        )

    def _handle_frame_success(self, frame: np.ndarray):
        captured_at = datetime.now()
        frame_copy = frame.copy()
        # History and event buffers share one immutable capture. Public
        # readers receive their own mutable arrays.
        frame_copy.setflags(write=False)
        with self._preview_condition:
            self._frame_sequence += 1
            self._latest_frame = frame_copy
            self._last_frame_at = captured_at
            self._preview_condition.notify_all()
        self._frame_history.append(
            {
                "captured_at": captured_at,
                "frame": frame_copy,
            }
        )
        if bool(self.config.event_recording_enabled):
            if (
                self._last_event_recorded_at is None
                or (captured_at - self._last_event_recorded_at).total_seconds() >= self._event_recording_interval
            ):
                self._event_frame_history.append({"captured_at": captured_at, "frame": frame_copy})
                self._last_event_recorded_at = captured_at
        self._last_frame_at = captured_at
        self._last_error = None
        self._read_failures = 0
        self._first_frame_received = True
        self._is_connected = True
        self._stream_state = "streaming"
        self._reconnect_counted_on_release = False
        self._track_frozen_frame(frame, captured_at)

    def _handle_read_failure(self):
        self._read_failures += 1
        self._last_error = "frame_read_failed"

        if self._read_failures < self._max_read_failures:
            return

        self._is_connected = False
        self._stream_state = "reconnecting"
        self._reconnect_attempts += 1
        self._reconnect_counted_on_release = True
        self._release_capture()
        self._latest_frame = None
        self._last_frame_at = None
        self._first_frame_received = False
        self._read_failures = 0
        self._reset_frozen_frame_tracking()
        self._reset_frame_history()

    def _attempt_reconnect(self):
        if not self._is_running:
            return

        self._stream_state = "reconnecting"
        if self._reconnect_counted_on_release:
            self._reconnect_counted_on_release = False
        else:
            self._reconnect_attempts += 1
        self._open_capture(self.config.rtsp_url)

    def _build_frame_signature(self, frame: np.ndarray) -> Optional[bytes]:
        if frame is None or frame.size == 0:
            return None

        if len(frame.shape) == 2:
            gray = frame
        else:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        # Keep the signature tiny and exact so truly frozen frames remain
        # bit-identical while ordinary live noise usually changes at least one
        # sampled pixel.
        sample = cv2.resize(gray, (32, 18), interpolation=cv2.INTER_AREA)
        return sample.tobytes()

    def _get_frame_repeat_seconds(self, now: Optional[datetime] = None) -> float:
        if not self._frame_repeat_started_at:
            return 0.0

        current = now or datetime.now()
        return max(0.0, (current - self._frame_repeat_started_at).total_seconds())

    def _reset_frozen_frame_tracking(self):
        self._frame_signature = None
        self._frame_signature_changed_at = None
        self._frame_repeat_started_at = None
        self._frame_repeat_count = 0
        self._frozen_frame_suspected = False

    def _reset_frame_history(self):
        with self._sample_lock:
            self._decision_sample = None
        self._frame_history.clear()
        self._event_frame_history.clear()
        self._last_event_recorded_at = None

    def _track_frozen_frame(self, frame: np.ndarray, captured_at: datetime):
        signature = self._build_frame_signature(frame)
        if signature is None:
            self._reset_frozen_frame_tracking()
            return

        if self._frame_signature is None:
            self._frame_signature = signature
            self._frame_signature_changed_at = captured_at
            self._frame_repeat_started_at = None
            self._frame_repeat_count = 0
            self._frozen_frame_suspected = False
            return

        if signature != self._frame_signature:
            self._frame_signature = signature
            self._frame_signature_changed_at = captured_at
            self._frame_repeat_started_at = None
            self._frame_repeat_count = 0
            self._frozen_frame_suspected = False
            if self._stream_state == "frozen_suspected":
                self._stream_state = "streaming"
            return

        if self._frame_repeat_started_at is None:
            self._frame_repeat_started_at = self._frame_signature_changed_at or captured_at

        self._frame_repeat_count += 1
        repeat_seconds = self._get_frame_repeat_seconds(captured_at)
        self._frozen_frame_suspected = bool(
            self._frame_repeat_count >= self._frozen_repeat_count_threshold
            and repeat_seconds >= self._frozen_repeat_seconds_threshold
        )
        if self._frozen_frame_suspected:
            self._stream_state = "frozen_suspected"

    def _empty_people_score(self, reason: str) -> Dict[str, Any]:
        return {
            "detected": False,
            "confidence": 0.0,
            "features": {"reason": reason},
        }

    def _score_people(self, frame: np.ndarray, delta_seconds: float = 1.0) -> Dict[str, Any]:
        """Return occupancy scoring for the detection ROI."""
        detection_roi = self.roi_manager.get_detection_roi()
        mask = self.roi_manager.generate_mask(frame.shape[:2])
        ai_score = self.ai_vision_detector.update(
            frame,
            detection_roi,
            mask=mask,
            candidate_state="uncertain",
        )
        classic_score = self.occupancy_detector.update(
            frame,
            detection_roi,
            mask=mask,
            delta_seconds=delta_seconds,
            empty_verified=bool(
                ai_score.get("state") in {"none", "object"}
                and ai_observation_time(ai_score, self.config.ai_result_max_age_seconds) is not None
            ),
        )
        score = self._fuse_occupancy_score(classic_score, ai_score)
        self._last_occupancy_score = score
        self._last_people_score = {
            "detected": bool(score.get("state") == "person"),
            "confidence": score.get("confidence", 0.0),
            "features": score.get("features", {}),
        }
        return score

    def _fuse_occupancy_score(self, classic_score: Dict[str, Any], ai_score: Dict[str, Any]) -> Dict[str, Any]:
        # Foreground shape remains diagnostic; it cannot supply positive
        # person evidence or silently take over when the model is unavailable.
        fused = {"state": "unknown", "detected": False, "confidence": 0.0,
                 "reason": "person_model_unavailable", "source": "ai_model",
                 "features": dict((classic_score or {}).get("features") or {})}
        fused["classic"] = {
            "state": (classic_score or {}).get("state", "none"),
            "confidence": (classic_score or {}).get("confidence", 0.0),
            "reason": (classic_score or {}).get("reason", ""),
        }
        fused["ai"] = ai_score

        if not self.config.ai_vision_enabled or not ai_score or ai_score.get("status") != "inferred":
            fused["reason"] = "person_model_" + str((ai_score or {}).get("status") or "unavailable")
            return fused

        ai_state = str(ai_score.get("state") or "none")
        ai_confidence = float(ai_score.get("confidence", 0.0) or 0.0)
        observed_at = ai_observation_time(ai_score, self.config.ai_result_max_age_seconds)
        ai_fresh = observed_at is not None
        ai_age_seconds = time.time() - observed_at if ai_fresh else None

        if (
            ai_state == "person"
            and ai_confidence >= float(self.config.ai_vision_person_confirm_threshold)
            and ai_fresh
        ):
            fused.update(
                {
                    "state": "person",
                    "detected": True,
                    "confidence": ai_confidence,
                    "reason": "ai_model_person_review",
                }
            )
        elif ai_fresh and ai_state in {"none", "object"}:
            fused.update(state="none", reason="ai_model_no_person")
        elif ai_fresh and ai_state == "person":
            fused.update(state="uncertain", reason="ai_person_below_confirm_threshold", confidence=ai_confidence)
        else:
            fused["reason"] = "ai_result_expired_or_invalid"
        features = dict(fused.get("features") or {})
        features["ai_review"] = {
            "status": ai_score.get("status"),
            "state": ai_score.get("state"),
            "confidence": ai_score.get("confidence"),
            "target_count": ai_score.get("target_count", 0),
            "inference_ms": ai_score.get("inference_ms"),
            "age_seconds": round(ai_age_seconds, 3) if ai_age_seconds is not None else None,
            "fresh": ai_fresh,
        }
        fused["features"] = features
        return fused

    def _detect_people(self, frame: np.ndarray) -> bool:
        """
        Lightweight occupant detection inside the detection ROI.

        This stays intentionally simple so idle-mode processing remains cheap.
        """

        score = self._score_people(frame)
        return bool(score.get("state") == "person")

    def _process_state_frame(self, **kwargs):
        try:
            return self.state_machine.process_frame(**kwargs)
        except TypeError:
            legacy_kwargs = dict(kwargs)
            if 'cabin_running' in legacy_kwargs:
                legacy_kwargs['is_moving'] = legacy_kwargs['cabin_running']
            legacy_kwargs.pop("occupancy_state", None)
            legacy_kwargs.pop("door_block_suppressed", None)
            legacy_kwargs.pop("door_block_confirmed", None)
            legacy_kwargs.pop("door_block_reason", None)
            legacy_kwargs.pop("occupancy_recovery_allowed", None)
            legacy_kwargs.pop('door_delta_seconds', None)
            legacy_kwargs.pop('cabin_running', None)
            legacy_kwargs.pop('occupancy_held', None)
            legacy_kwargs.pop("door_cycle_suppressed", None)
            legacy_kwargs.pop("door_cycle_evidence_valid", None)
            legacy_kwargs.pop("door_state", None)
            legacy_kwargs.pop("evidence_valid", None)
            legacy_kwargs.pop("occupancy_evidence_valid", None)
            return self.state_machine.process_frame(**legacy_kwargs)

    def _handle_state_change(self, context, **kwargs):
        self._emit("on_state_change", context=context, **kwargs)

    def _handle_alarm(self, context, **kwargs):
        self._emit("on_alarm", context=context)

    def _handle_door_block(self, context, **kwargs):
        self._emit("on_door_block", context=context, **kwargs)

    def _handle_door_cycle(self, context, **kwargs):
        self._emit("on_door_cycle", context=context, **kwargs)

    def _handle_notification(self, context, **kwargs):
        self._emit("on_notification", notification_type=kwargs.get("notification_type"))

    def register_callback(self, event: str, callback: Callable):
        if event in self._callbacks:
            self._callbacks[event].append(callback)

    def _emit(self, event: str, **kwargs):
        for callback in self._callbacks.get(event, []):
            try:
                callback(**kwargs)
            except Exception as exc:
                self._runtime_log.print(
                    f"{self.elevator_id}:callback_error:{event}",
                    f"Callback error: {exc}",
                    interval_seconds=30.0,
                )

    def preview_sample(self, include_stale: bool = False):
        """Read-only internal snapshot. Never hold the capture lock while encoding."""
        self._ensure_freshness()
        with self._sample_lock:
            if self._latest_frame is None or (not include_stale and not self._is_frame_fresh()):
                return None, None
            return self._latest_frame, self._frame_sequence

    def wait_for_preview_frame(
        self,
        last_marker=None,
        timeout_seconds: float = 2.0,
        *,
        copy: bool = False,
    ) -> tuple[Optional[np.ndarray], Optional[int]]:
        """Wait for the next decoded monitor frame so live preview avoids opening a duplicate RTSP capture."""
        deadline = time.monotonic() + max(0.05, float(timeout_seconds or 2.0))
        with self._preview_condition:
            while self._is_running:
                if self._latest_frame is not None and self._frame_sequence != last_marker:
                    frame = self._latest_frame.copy() if copy else self._latest_frame
                    return frame, self._frame_sequence

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if self._latest_frame is not None and self._is_frame_fresh():
                        frame = self._latest_frame.copy() if copy else self._latest_frame
                        return frame, self._frame_sequence
                    return None, last_marker

                self._preview_condition.wait(timeout=min(remaining, 0.25))

            if self._latest_frame is not None and self._is_frame_fresh():
                frame = self._latest_frame.copy() if copy else self._latest_frame
                return frame, self._frame_sequence
            return None, last_marker

    def get_latest_frame(self, include_stale: bool = False) -> Optional[np.ndarray]:
        frame, _ = self.preview_sample(include_stale)
        return frame.copy() if frame is not None else None

    def get_frame_near(self, target_at: Optional[datetime], max_age_seconds: float = 3.0) -> Optional[np.ndarray]:
        if target_at is None or not self._frame_history:
            return None

        best_match = None
        best_delta_seconds = None
        for item in self._frame_history:
            captured_at = item.get("captured_at")
            frame = item.get("frame")
            if captured_at is None or frame is None:
                continue

            delta_seconds = abs((captured_at - target_at).total_seconds())
            if delta_seconds > max_age_seconds:
                continue

            if best_delta_seconds is None or delta_seconds < best_delta_seconds:
                best_delta_seconds = delta_seconds
                best_match = frame

        if best_match is None:
            return None

        return best_match.copy()

    def get_evidence_frames_near(
        self,
        target_at: Optional[datetime],
        max_age_seconds: float = 5.0,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        if target_at is None or not self._frame_history or limit <= 0:
            return []

        candidates: List[Dict[str, Any]] = []
        for item in self._frame_history:
            captured_at = item.get("captured_at")
            frame = item.get("frame")
            if captured_at is None or frame is None:
                continue

            delta_seconds = abs((captured_at - target_at).total_seconds())
            if delta_seconds > max_age_seconds:
                continue

            candidates.append(
                {
                    "captured_at": captured_at,
                    "delta_seconds": delta_seconds,
                    'offset_seconds': (captured_at-target_at).total_seconds(),
                    "frame": frame,
                }
            )

        candidates.sort(key=lambda item: item["delta_seconds"])
        selected = sorted(candidates[:limit], key=lambda item: item["captured_at"])
        return [
            {
                "captured_at": item["captured_at"],
                "delta_seconds": round(float(item["delta_seconds"]), 4),
                'offset_seconds': round(float(item['offset_seconds']),4),
                "frame": item["frame"].copy(),
            }
            for item in selected
        ]

    def get_event_recording_frames(self, target_at: Optional[datetime]) -> List[Dict[str, Any]]:
        """Return a sampled pre-event ring buffer suitable for MP4 evidence."""
        if not bool(self.config.event_recording_enabled) or not self._event_frame_history:
            return []
        event_at = target_at or datetime.now()
        earliest = event_at.timestamp() - max(1.0, float(self.config.event_recording_pre_seconds))
        items = []
        for item in self._event_frame_history:
            captured_at = item.get("captured_at")
            frame = item.get("frame")
            if captured_at is None or frame is None or captured_at.timestamp() < earliest:
                continue
            if captured_at <= event_at:
                items.append({"captured_at": captured_at, "frame": frame.copy()})
        return items

    def get_latest_stats(self) -> Dict[str, Any]:
        return self._latest_stats

    def get_decision_sample(self, *, trigger=False):
        with self._sample_lock:
            sample = (self._active_decision_sample if trigger and self._active_decision_thread == threading.get_ident()
                      and self._active_decision_sample is not None else self._decision_sample)
            if sample is None:
                return None
            return {**sample, 'frame': sample['frame'].copy(), 'stats': copy.deepcopy(sample['stats'])}

    def get_frame_shape(self) -> Dict[str, int]:
        height, width = self.roi_manager._frame_shape[:2]
        return {"height": int(height), "width": int(width)}

    def get_roi_health(self) -> Dict[str, Any]:
        frame_shape = self.get_frame_shape()
        frame_height = frame_shape["height"]
        frame_width = frame_shape["width"]
        rois = self.roi_manager.get_all()
        required_types = ("door", "detection")
        optional_types = ("floor_display", "doorway")
        present_types = {roi.type for roi in rois if roi.enabled}
        missing_required = [roi_type for roi_type in required_types if roi_type not in present_types]
        missing_optional = [roi_type for roi_type in optional_types if roi_type not in present_types]
        issues: List[Dict[str, Any]] = []

        for roi_type in missing_required:
            code = f"{roi_type}_roi_missing" if roi_type != "detection" else "detection_roi_missing"
            issues.append(
                {
                    "code": code,
                    "type": roi_type,
                    "message": f"{roi_type} ROI is missing",
                }
            )

        for roi in rois:
            if not roi.enabled:
                continue
            geometry = {
                "x": int(roi.x),
                "y": int(roi.y),
                "width": int(roi.width),
                "height": int(roi.height),
            }
            if roi.width <= 0 or roi.height <= 0:
                issues.append(
                    {
                        "code": "roi_invalid",
                        "type": roi.type,
                        "name": roi.name,
                        "geometry": geometry,
                        "message": "ROI width and height must be positive",
                    }
                )
                continue
            if roi.width * roi.height < 100:
                issues.append(
                    {
                        "code": "roi_too_small",
                        "type": roi.type,
                        "name": roi.name,
                        "geometry": geometry,
                        "message": "ROI area is too small for stable detection",
                    }
                )
            if (
                roi.x < 0
                or roi.y < 0
                or roi.x + roi.width > frame_width
                or roi.y + roi.height > frame_height
            ):
                issues.append(
                    {
                        "code": "roi_out_of_frame",
                        "type": roi.type,
                        "name": roi.name,
                        "geometry": geometry,
                        "message": "ROI is outside the current video frame",
                    }
                )

        return {
            "status": "valid" if not issues else "invalid",
            "frame_shape": frame_shape,
            "missing_required": missing_required,
            "missing_optional": missing_optional,
            "issues": issues,
            "rois": [roi.to_dict() for roi in rois],
        }

    def get_status(self) -> Dict[str, Any]:
        return {
            "elevator_id": self.elevator_id,
            "elevator_name": self.config.elevator_name,
            "is_connected": self._is_connected,
            "is_running": self._is_running,
            "state": self.state_machine.get_status(),
            "stats": self._stats,
            "fps": self._stats.get("fps", 0),
            "ai_vision": self.ai_vision_detector.get_status(),
        }

    def get_diagnostics(self) -> Dict[str, Any]:
        self._ensure_freshness()
        return {
            "elevator_id": self.elevator_id,
            "elevator_name": self.config.elevator_name,
            "rtsp_url": self.config.rtsp_url,
            "is_connected": self._is_connected,
            "is_running": self._is_running,
            "latest_frame_available": self._is_frame_fresh(),
            "last_frame_at": self._last_frame_at.isoformat() if self._last_frame_at else None,
            "last_frame_age_seconds": self._get_last_frame_age_seconds(),
            "pipeline_timing": dict(self._pipeline_timing),
            "last_error": self._last_error,
            'doorway': {**self._last_doorway_stats, 'baseline_verified': self.doorway_obstruction.verified},
            'failed_closure': self.failed_closure.status(),
            'running_evidence': dict(self._running_evidence),
            'safety_state': self.state_machine.get_status(),
            'person_continuity': dict((self._latest_stats or {}).get('evidence_consensus') or {}),
            'running_readiness': self._running_readiness(),
            "read_failures": self._read_failures,
            "fps": self._stats.get("fps", 0),
            "stream_state": self._stream_state,
            "first_frame_received": self._first_frame_received,
            "reconnect_attempts": self._reconnect_attempts,
            "frozen_frame_suspected": self._frozen_frame_suspected,
            "frame_repeat_count": self._frame_repeat_count,
            "frame_repeat_seconds": round(self._get_frame_repeat_seconds(), 2),
            "frame_signature_changed_at": (
                self._frame_signature_changed_at.isoformat() if self._frame_signature_changed_at else None
            ),
            "effective_online": self._is_effectively_online(),
            "roi_health": self.get_roi_health(),
            "ai_vision": self.ai_vision_detector.get_status(),
        }

    def _running_readiness(self):
        from ..services.running_readiness import running_readiness
        return running_readiness(type('ConfiguredROIs', (), {'rois': [*self.roi_manager.get_rois_by_type('floor_display'),
                                                                   *self.roi_manager.get_motion_rois()]})(),
                                 dict(running_evidence=self._running_evidence))

    def apply_system_settings(self, system_config) -> None:
        if system_config is None:
            return

        self.config.ai_vision_enabled = bool(getattr(system_config, "ai_vision_enabled", self.config.ai_vision_enabled))
        self.config.ai_vision_backend = str(getattr(system_config, "ai_vision_backend", self.config.ai_vision_backend))
        self.config.ai_vision_model_path = str(
            getattr(system_config, "ai_vision_model_path", self.config.ai_vision_model_path) or ""
        )
        self.config.ai_vision_input_size = int(
            getattr(system_config, "ai_vision_input_size", self.config.ai_vision_input_size) or 640
        )
        self.config.ai_vision_confidence_threshold = float(
            getattr(
                system_config,
                "ai_vision_confidence_threshold",
                self.config.ai_vision_confidence_threshold,
            )
            or 0.35
        )
        self.config.ai_vision_nms_threshold = float(
            getattr(system_config, "ai_vision_nms_threshold", self.config.ai_vision_nms_threshold) or 0.45
        )
        self.config.ai_vision_min_interval_seconds = float(
            getattr(
                system_config,
                "ai_vision_min_interval_seconds",
                self.config.ai_vision_min_interval_seconds,
            )
            or 1.0
        )
        self.config.ai_vision_trigger_mode = "always"
        self.config.ai_vision_person_confirm_threshold = float(
            getattr(
                system_config,
                "ai_vision_person_confirm_threshold",
                self.config.ai_vision_person_confirm_threshold,
            )
            or 0.55
        )
        self.config.ai_vision_dnn_engine = str(
            getattr(system_config, "ai_vision_dnn_engine", self.config.ai_vision_dnn_engine) or "auto"
        )
        self.config.ai_vision_runtime = str(
            getattr(system_config, "ai_vision_runtime", self.config.ai_vision_runtime) or ""
        )
        self.config.ai_vision_pool_size = int(
            getattr(system_config, "ai_vision_pool_size", self.config.ai_vision_pool_size) or 0
        )
        self.ai_vision_detector.close()
        self.ai_vision_detector = AIVisionDetector(config=self.config.to_ai_vision_config())
        self.evidence_consensus.reset()
        self.state_machine._invalidate_occupancy_candidate()

    def apply_elevator_settings(self, elevator_record) -> None:
        self.failed_closure.reset()
        config = getattr(elevator_record, "config", None)
        if config is not None:
            self.config.suspect_threshold = int(getattr(config, "suspect_threshold", self.config.suspect_threshold))
            self.config.tip_notification_time = int(
                getattr(config, "tip_notification_time", self.config.tip_notification_time)
            )
            self.config.door_block_time = int(getattr(config, "door_block_time", self.config.door_block_time))
            self.config.door_block_quiet_time = int(
                getattr(config, "door_block_quiet_time", self.config.door_block_quiet_time)
            )
            self.config.door_stable_time = int(getattr(config, "door_stable_time", self.config.door_stable_time))
            self.config.door_variance_threshold = float(
                getattr(config, "door_variance_threshold", self.config.door_variance_threshold)
            )
            self.config.flow_threshold = float(getattr(config, "flow_threshold", self.config.flow_threshold))
            self.config.floor_display_stable_stop_seconds = float(
                getattr(
                    config,
                    "floor_display_stable_stop_seconds",
                    self.config.floor_display_stable_stop_seconds,
                )
            )
            self.config.door_consecutive_frames = int(
                getattr(config, "consecutive_frames", self.config.door_consecutive_frames)
            )
            self.config.door_cycle_window_seconds = int(
                getattr(config, "door_cycle_window_seconds", self.config.door_cycle_window_seconds)
            )
            self.config.door_cycle_count_threshold = int(
                getattr(config, "door_cycle_count_threshold", self.config.door_cycle_count_threshold)
            )
            self.config.door_cycle_cooldown = int(
                getattr(config, "door_cycle_cooldown", self.config.door_cycle_cooldown)
            )
            self.config.motion_region_min_active_count = int(
                getattr(config, "motion_region_min_active_count", self.config.motion_region_min_active_count)
            )
            self.config.evidence_short_window_seconds = float(
                getattr(config, "evidence_short_window_seconds", self.config.evidence_short_window_seconds)
            )
            self.config.evidence_review_window_seconds = float(
                getattr(config, "evidence_review_window_seconds", self.config.evidence_review_window_seconds)
            )
            self.config.ai_result_max_age_seconds = float(
                getattr(config, "ai_result_max_age_seconds", self.config.ai_result_max_age_seconds)
            )

        # 仅更新阈值，不调用 reset()：保留 trap_timer / last_alarm_time 等运行时
        # 上下文，避免运行中调参数导致正在计时的困人检测归零而漏报。
        self.state_machine.config = self.config.to_state_config()
        self.door_detector = AdaptiveDoorDetector(
            variance_threshold=self.config.door_variance_threshold,
            consecutive_frames=self.config.door_consecutive_frames,
        )
        self.motion_detector = MotionDetector(config=self.config.to_motion_config())
        self._motion_region_detectors.clear()
        self.occupancy_detector = OccupancyDetector()
        self.ai_vision_detector.close()
        self.ai_vision_detector = AIVisionDetector(config=self.config.to_ai_vision_config())
        self.evidence_consensus = EvidenceConsensus(EvidenceConsensusConfig(
            short_window_seconds=self.config.evidence_short_window_seconds,
            review_window_seconds=self.config.evidence_review_window_seconds,
            ai_result_max_age_seconds=self.config.ai_result_max_age_seconds,
        ))
        self._motion_fps_threshold = max(0.35, float(self.config.flow_threshold))
        self._floor_display_stable_stop_seconds = max(
            0.5,
            float(self.config.floor_display_stable_stop_seconds),
        )
        self._door_block_suppression_grace_seconds = self._resolve_door_block_suppression_grace_seconds()
        self._door_block_suppression_grace_remaining = 0.0
        self._last_door_block_suppression_reason = ""
        self._last_people_score = self._empty_people_score("settings_reloaded")
        self._last_occupancy_score = {
            "state": "none",
            "detected": False,
            "confidence": 0.0,
            "reason": "settings_reloaded",
            "features": {"reason": "settings_reloaded"},
        }
        self._last_state_tick_at = None
        self._last_process_at = None
        self._floor_display_recent_change_seconds = 0.0
        self._floor_display_stable_seconds = 0.0
        self._floor_display_patch = None
        self._latest_stats = {}
        self.roi_manager.clear()

        for roi in getattr(elevator_record, "rois", []) or []:
            if roi.type == "door":
                self.set_door_roi(roi.x, roi.y, roi.width, roi.height)
            elif roi.type == "mask":
                self.add_mask_roi(roi.x, roi.y, roi.width, roi.height, roi.name)
            elif roi.type == "detection":
                self.set_detection_roi(roi.x, roi.y, roi.width, roi.height)
            elif roi.type == "floor_display":
                self.set_floor_display_roi(roi.x, roi.y, roi.width, roi.height)
            elif roi.type == "motion":
                self.add_motion_roi(roi.x, roi.y, roi.width, roi.height, roi.name)
            elif roi.type == "doorway":
                self.set_doorway_roi(roi.x, roi.y, roi.width, roi.height)

    def set_door_roi(self, x: int, y: int, width: int, height: int):
        roi = ROI(
            id="door_1",
            name="door-roi",
            type="door",
            x=x,
            y=y,
            width=width,
            height=height,
            color=(0, 255, 0),
        )
        self.roi_manager.add_roi(roi)
        self.occupancy_detector.reset()
        self.ai_vision_detector.reset()
        self.evidence_consensus.reset()
        self.state_machine._invalidate_occupancy_candidate()

    def add_mask_roi(self, x: int, y: int, width: int, height: int, name: str = ""):
        roi = ROI(
            id=f"mask_{int(time.time())}",
            name=name or f"mask-roi-{len(self.roi_manager.get_mask_rois()) + 1}",
            type="mask",
            x=x,
            y=y,
            width=width,
            height=height,
            color=(128, 128, 128),
        )
        self.roi_manager.add_roi(roi)
        self.occupancy_detector.reset()
        self.ai_vision_detector.reset()
        self.evidence_consensus.reset()
        self.state_machine._invalidate_occupancy_candidate()

    def set_detection_roi(self, x: int, y: int, width: int, height: int):
        roi = ROI(
            id="detection_1",
            name="detection-roi",
            type="detection",
            x=x,
            y=y,
            width=width,
            height=height,
            color=(255, 0, 255),
        )
        self.roi_manager.add_roi(roi)
        self.occupancy_detector.reset()
        self.ai_vision_detector.reset()
        self.evidence_consensus.reset()
        self.state_machine._invalidate_occupancy_candidate()

    def set_floor_display_roi(self, x: int, y: int, width: int, height: int):
        roi = ROI(
            id="floor_display_1",
            name="floor-display-roi",
            type="floor_display",
            x=x,
            y=y,
            width=width,
            height=height,
            color=(255, 255, 0),
        )
        self.roi_manager.add_roi(roi)

    def add_motion_roi(self, x: int, y: int, width: int, height: int, name: str = ""):
        sequence = len(self.roi_manager.get_motion_rois()) + 1
        roi = ROI(
            id=f"motion_{sequence}",
            name=name or f"motion-roi-{sequence}",
            type="motion",
            x=x,
            y=y,
            width=width,
            height=height,
            color=(0, 215, 255),
        )
        self.roi_manager.add_roi(roi)

    def set_doorway_roi(self, x: int, y: int, width: int, height: int):
        old = self.roi_manager.get_doorway_roi()
        if old is not None and (old.x, old.y, old.width, old.height) != (x, y, width, height):
            self.doorway_obstruction.invalidate()
        roi = ROI(
            id="doorway_1",
            name="doorway-threshold-roi",
            type="doorway",
            x=x,
            y=y,
            width=width,
            height=height,
            color=(0, 165, 255),
        )
        self.roi_manager.add_roi(roi)
        self._doorway_previous_gray = None
        self._doorway_reference_gray = None
        self._doorway_stationary_seconds = 0.0

    def auto_calibrate(self, frames: List[np.ndarray]):
        if not frames:
            return

        door_roi = self.roi_manager.get_door_roi()

        self.door_detector = AdaptiveDoorDetector(
            variance_threshold=self.config.door_variance_threshold,
            consecutive_frames=self.config.door_consecutive_frames,
        )
        if door_roi:
            self.door_detector.set_roi(
                DoorROI(
                    x=door_roi.x,
                    y=door_roi.y,
                    width=door_roi.width,
                    height=door_roi.height,
                )
            )

        for frame in frames:
            self.door_detector.detect(frame, calibrate=True)

        self.capture_closed_door_reference(frames)
        self.motion_detector.calibrate(frames)

        self.config.door_variance_threshold = self.door_detector.variance_threshold
        self.config.flow_threshold = self.motion_detector.config.flow_threshold

        auto_masks = self.roi_manager.auto_detect_mask_regions(frames)
        for mask in auto_masks:
            self.roi_manager.add_roi(mask)

    def collect_calibration_frames(
        self,
        duration_seconds: float = 10.0,
        sample_count: int = 30,
        poll_interval: float = 0.2,
    ) -> List[np.ndarray]:
        deadline = time.time() + max(duration_seconds, 0.1)
        frames: List[np.ndarray] = []
        last_frame_marker: Optional[str] = None

        while time.time() < deadline and len(frames) < sample_count:
            frame = self.get_latest_frame()
            frame_at = self._last_frame_at.isoformat() if self._last_frame_at else None

            if frame is not None and frame_at and frame_at != last_frame_marker:
                frames.append(frame.copy())
                last_frame_marker = frame_at

            time.sleep(max(poll_interval, 0.05))

        return frames

    def reset(self):
        self.failed_closure.reset()
        self.state_machine.reset()
        self.evidence_consensus.reset()
        self._last_process_at = None
        self._last_state_tick_at = None
        self.door_detector.reset()
        self.motion_detector.reset()
        self.occupancy_detector.reset()
        self.ai_vision_detector.reset()
        self._floor_display_recent_change_seconds = 0.0
        self._floor_display_stable_seconds = 0.0
        self._floor_display_patch = None
        self._door_block_suppression_grace_seconds = self._resolve_door_block_suppression_grace_seconds()
        self._door_block_suppression_grace_remaining = 0.0
        self._last_door_block_suppression_reason = ""
        self._stream_state = "disconnected"
        self._first_frame_received = False
        self._reconnect_attempts = 0
        self._is_connected = False
        self._last_frame_at = None
        self._latest_frame = None
        self._read_failures = 0
        self._latest_stats = {}
        self._last_people_score = self._empty_people_score("not_processed")
        self._reset_frozen_frame_tracking()
        self._reset_frame_history()
        self._stats = {
            "frames_processed": 0,
            "fps": 0,
            "last_update": None,
            "uptime": 0,
        }
