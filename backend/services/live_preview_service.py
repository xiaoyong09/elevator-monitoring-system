"""
High-FPS live preview stream management.

This module intentionally stays separate from ElevatorMonitor. The monitor can
keep a low detection cadence while operator-facing preview reads the camera
stream independently.
"""

from __future__ import annotations

from dataclasses import dataclass
import threading
import time
from typing import Callable, Dict, Optional, Tuple

import cv2

from ..utils.preview_cache import PreviewCache
from ..utils.opencv_compat import (
    CaptureSettings,
    apply_capture_tuning,
    build_capture_open_params,
    create_video_capture,
    is_capture_opened,
    release_capture,
)


def _coerce_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_live_preview_target_fps(value, default: int = 45) -> int:
    fps = _coerce_int(value, default)
    return max(1, min(60, fps))


def normalize_live_preview_max_width(value, default: int = 1280) -> int:
    width = _coerce_int(value, default)
    return max(320, min(1920, width))


def normalize_live_preview_quality(value, default: int = 70) -> int:
    quality = _coerce_int(value, default)
    return max(40, min(95, quality))


def normalize_live_preview_idle_timeout(value, default: int = 15) -> int:
    timeout = _coerce_int(value, default)
    return max(0, min(300, timeout))


@dataclass(frozen=True)
class LivePreviewSettings:
    target_fps: int = 45
    max_fps: int = 60
    max_width: int = 1280
    quality: int = 70
    idle_timeout_seconds: int = 15
    capture_open_timeout_msec: int = 3000
    capture_read_timeout_msec: int = 1000
    capture_buffer_size: int = 1

    @classmethod
    def build(
        cls,
        *,
        target_fps=None,
        max_width=None,
        quality=None,
        idle_timeout_seconds=None,
        capture_open_timeout_msec=None,
        capture_read_timeout_msec=None,
        capture_buffer_size=None,
    ) -> "LivePreviewSettings":
        target = normalize_live_preview_target_fps(target_fps)
        return cls(
            target_fps=target,
            max_fps=target,
            max_width=normalize_live_preview_max_width(max_width),
            quality=normalize_live_preview_quality(quality),
            idle_timeout_seconds=normalize_live_preview_idle_timeout(idle_timeout_seconds),
            capture_open_timeout_msec=max(500, min(30000, _coerce_int(capture_open_timeout_msec, 3000))),
            capture_read_timeout_msec=max(200, min(10000, _coerce_int(capture_read_timeout_msec, 1000))),
            capture_buffer_size=max(1, min(8, _coerce_int(capture_buffer_size, 1))),
        )


CaptureFactory = Callable[[str, LivePreviewSettings], object]


class LivePreviewSource:
    """Shared camera reader for one elevator's live preview channel."""

    def __init__(
        self,
        elevator_id: str,
        stream_url: str,
        settings: Optional[LivePreviewSettings] = None,
        *,
        capture_factory: Optional[CaptureFactory] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.elevator_id = elevator_id
        self.stream_url = stream_url
        self._settings = settings or LivePreviewSettings.build()
        self._capture_factory = capture_factory
        self._clock = clock

        self._condition = threading.Condition()
        self.preview_cache = PreviewCache()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._latest_frame = None
        self._latest_frame_at: Optional[float] = None
        self._frame_sequence = 0
        self._source_fps = 0.0
        self._read_failures = 0
        self._last_error = ""
        self._state = "idle"
        self._consumer_count = 0
        self._consumer_fps_requests: list[int] = []
        self._idle_since: Optional[float] = None
        self._encode_lock = threading.Lock()
        self._encoded_cache: Dict[Tuple[Optional[int], Optional[int], int], bytes] = {}
        self._encoded_cache_marker: Optional[int] = None

    def update_settings(self, settings: LivePreviewSettings) -> None:
        with self._condition:
            self._settings = settings
            self._condition.notify_all()

    def acquire(self, target_fps: Optional[int] = None) -> None:
        with self._condition:
            self._consumer_count += 1
            if target_fps is not None:
                bounded_fps = max(1, min(self._settings.max_fps, _coerce_int(target_fps, self._settings.target_fps)))
                self._consumer_fps_requests.append(bounded_fps)
            self._idle_since = None
            should_start = not self._thread or not self._thread.is_alive()
            if should_start:
                self._stop_event.clear()
                self._state = "starting"
                self._thread = threading.Thread(
                    target=self._run,
                    name=f"live-preview-{self.elevator_id}",
                    daemon=True,
                )
                self._thread.start()
            self._condition.notify_all()

    def release(self, target_fps: Optional[int] = None) -> None:
        should_stop_now = False
        with self._condition:
            self._consumer_count = max(0, self._consumer_count - 1)
            if target_fps is not None and self._consumer_fps_requests:
                bounded_fps = max(1, min(self._settings.max_fps, _coerce_int(target_fps, self._settings.target_fps)))
                try:
                    self._consumer_fps_requests.remove(bounded_fps)
                except ValueError:
                    self._consumer_fps_requests.pop(0)
            elif self._consumer_count == 0:
                self._consumer_fps_requests.clear()
            if self._consumer_count == 0:
                self._idle_since = self._clock()
                should_stop_now = self._settings.idle_timeout_seconds <= 0
            self._condition.notify_all()

        if should_stop_now:
            self.stop()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        with self._condition:
            self._consumer_count = 0
            self._consumer_fps_requests.clear()
            self._idle_since = self._clock()
            self._condition.notify_all()

        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)

        with self._condition:
            if not self._thread or not self._thread.is_alive():
                self._thread = None
                self._state = "stopped"
                self._condition.notify_all()

    def is_running(self) -> bool:
        thread = self._thread
        return bool(thread and thread.is_alive())

    def wait_for_frame(
        self,
        last_marker=None,
        timeout_seconds: float = 2.0,
        *,
        copy: bool = True,
    ) -> Tuple[object, Optional[int]]:
        deadline = self._clock() + timeout_seconds
        with self._condition:
            while not self._stop_event.is_set():
                if self._latest_frame is not None and self._frame_sequence != last_marker:
                    frame = self._latest_frame.copy() if copy else self._latest_frame
                    return frame, self._frame_sequence

                remaining = deadline - self._clock()
                if remaining <= 0:
                    if self._latest_frame is not None:
                        frame = self._latest_frame.copy() if copy else self._latest_frame
                        return frame, self._frame_sequence
                    return None, last_marker

                self._condition.wait(timeout=min(remaining, 0.25))

            if self._latest_frame is not None:
                frame = self._latest_frame.copy() if copy else self._latest_frame
                return frame, self._frame_sequence
            return None, last_marker

    def get_encoded_jpeg(
        self,
        frame,
        marker: Optional[int],
        encode_fn: Callable[..., Tuple[object, object]],
        *,
        max_width: Optional[int],
        quality: int,
    ) -> Optional[bytes]:
        if frame is None:
            return None

        cache_key = (marker, max_width, int(quality))
        if marker is not None:
            with self._encode_lock:
                if marker != self._encoded_cache_marker:
                    self._encoded_cache.clear()
                    self._encoded_cache_marker = marker
                cached = self._encoded_cache.get(cache_key)
                if cached is not None:
                    return cached

        buffer, _ = encode_fn(frame, max_width=max_width, quality=quality)
        if buffer is None:
            return None
        payload = buffer.tobytes()

        if marker is not None:
            with self._encode_lock:
                if marker != self._encoded_cache_marker:
                    self._encoded_cache.clear()
                    self._encoded_cache_marker = marker
                if len(self._encoded_cache) >= 2:
                    self._encoded_cache.clear()
                self._encoded_cache[cache_key] = payload

        return payload

    def get_status(self) -> Dict[str, object]:
        with self._condition:
            return {
                "elevator_id": self.elevator_id,
                "stream_url": self.stream_url,
                "state": self._state,
                "consumer_count": self._consumer_count,
                "latest_frame_available": self._latest_frame is not None,
                "latest_frame_at": self._latest_frame_at,
                "frame_sequence": self._frame_sequence,
                "source_fps": round(self._source_fps, 2),
                "read_failures": self._read_failures,
                "last_error": self._last_error,
                "target_fps": self._settings.target_fps,
                "max_width": self._settings.max_width,
                "quality": self._settings.quality,
            }

    def _get_settings(self) -> LivePreviewSettings:
        with self._condition:
            return self._settings

    def _create_capture(self, settings: LivePreviewSettings):
        if self._capture_factory is not None:
            return self._capture_factory(self.stream_url, settings)

        if str(self.stream_url or "").strip().lower().startswith("rtsp://"):
            capture = self._create_rtsp_capture(settings)
        else:
            capture = cv2.VideoCapture(self.stream_url)
        self._apply_capture_options(capture, settings)
        return capture

    def _create_rtsp_capture(self, settings: LivePreviewSettings):
        ffmpeg_backend = getattr(cv2, "CAP_FFMPEG", None)
        if ffmpeg_backend is None:
            return cv2.VideoCapture(self.stream_url)

        last_capture = None
        for ffmpeg_options in (
            "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay|max_delay;200000",
            "rtsp_transport;udp|fflags;nobuffer|flags;low_delay|max_delay;200000",
        ):
            if last_capture is not None:
                self._release_capture(last_capture)
            capture = self._create_ffmpeg_capture(settings, ffmpeg_options)
            if self._capture_opened(capture):
                return capture
            last_capture = capture
        return last_capture or cv2.VideoCapture(self.stream_url)

    def _create_ffmpeg_capture(self, settings: LivePreviewSettings, ffmpeg_options: str):
        backend = getattr(cv2, "CAP_FFMPEG")
        return create_video_capture(
            self.stream_url,
            settings=self._capture_settings(settings),
            backend=backend,
            ffmpeg_options=ffmpeg_options,
        )

    @staticmethod
    def _build_capture_open_params(settings: LivePreviewSettings) -> list[int]:
        return build_capture_open_params(LivePreviewSource._capture_settings(settings))

    @staticmethod
    def _apply_capture_options(capture, settings: LivePreviewSettings) -> None:
        apply_capture_tuning(capture, LivePreviewSource._capture_settings(settings))

    @staticmethod
    def _capture_opened(capture) -> bool:
        return is_capture_opened(capture)

    @staticmethod
    def _release_capture(capture) -> None:
        release_capture(capture)

    @staticmethod
    def _capture_settings(settings: LivePreviewSettings) -> CaptureSettings:
        return CaptureSettings.build(
            open_timeout_msec=settings.capture_open_timeout_msec,
            read_timeout_msec=settings.capture_read_timeout_msec,
            buffer_size=settings.capture_buffer_size,
        )

    def _should_stop_for_idle(self, settings: LivePreviewSettings) -> bool:
        with self._condition:
            if self._consumer_count > 0:
                return False
            if self._idle_since is None:
                self._idle_since = self._clock()
                return False
            return self._clock() - self._idle_since >= settings.idle_timeout_seconds

    def _get_publish_fps(self, settings: LivePreviewSettings) -> int:
        with self._condition:
            if self._consumer_fps_requests:
                return max(1, min(settings.max_fps, max(self._consumer_fps_requests)))
            return max(1, settings.max_fps)

    def _run(self) -> None:
        capture = None
        frames_in_window = 0
        fps_window_started_at = self._clock()
        last_published_at = 0.0
        is_rtsp = str(self.stream_url or "").strip().lower().startswith("rtsp://")

        try:
            while not self._stop_event.is_set():
                settings = self._get_settings()
                if self._should_stop_for_idle(settings):
                    break

                if capture is None or not self._capture_opened(capture):
                    with self._condition:
                        self._state = "connecting"
                        self._last_error = ""
                        self._condition.notify_all()

                    capture = self._create_capture(settings)
                    if not self._capture_opened(capture):
                        self._release_capture(capture)
                        capture = None
                        with self._condition:
                            self._state = "error"
                            self._last_error = "capture_open_failed"
                            self._read_failures += 1
                            self._condition.notify_all()
                        self._stop_event.wait(1.0)
                        continue

                    with self._condition:
                        self._state = "streaming"
                        self._condition.notify_all()

                frame_started_at = self._clock()
                publish_fps = self._get_publish_fps(settings)
                min_publish_interval = 1.0 / max(1, publish_fps)
                use_grab_drain = (
                    is_rtsp
                    and callable(getattr(capture, "grab", None))
                    and callable(getattr(capture, "retrieve", None))
                )

                if use_grab_drain:
                    try:
                        grabbed = bool(capture.grab())
                    except Exception as exc:
                        grabbed = False
                        error = str(exc) or "frame_read_failed"
                    else:
                        error = "frame_read_failed"

                    if not grabbed:
                        self._release_capture(capture)
                        capture = None
                        with self._condition:
                            self._state = "recovering"
                            self._last_error = error
                            self._read_failures += 1
                            self._condition.notify_all()
                        self._stop_event.wait(0.1)
                        continue

                    now = self._clock()
                    if self._latest_frame is not None and (now - last_published_at) < min_publish_interval:
                        continue

                    try:
                        ok, frame = capture.retrieve()
                    except Exception as exc:
                        ok = False
                        frame = None
                        error = str(exc) or "frame_read_failed"
                    else:
                        error = "frame_read_failed"
                else:
                    try:
                        ok, frame = capture.read()
                    except Exception as exc:
                        ok = False
                        frame = None
                        error = str(exc) or "frame_read_failed"
                    else:
                        error = "frame_read_failed"

                if not ok or frame is None:
                    self._release_capture(capture)
                    capture = None
                    with self._condition:
                        self._state = "recovering"
                        self._last_error = error
                        self._read_failures += 1
                        self._condition.notify_all()
                    self._stop_event.wait(0.1)
                    continue

                now = self._clock()
                last_published_at = now
                frames_in_window += 1
                elapsed = now - fps_window_started_at
                with self._condition:
                    self._latest_frame = frame.copy()
                    self._latest_frame_at = now
                    self._frame_sequence += 1
                    self._state = "streaming"
                    self._last_error = ""
                    if elapsed >= 1.0:
                        self._source_fps = frames_in_window / elapsed
                        frames_in_window = 0
                        fps_window_started_at = now
                    self._condition.notify_all()

                if not use_grab_drain:
                    remaining = min_publish_interval - (self._clock() - frame_started_at)
                    if remaining > 0:
                        self._stop_event.wait(remaining)
        finally:
            self._release_capture(capture)
            with self._condition:
                self._state = "stopped"
                self._condition.notify_all()


class MonitorFramePreviewSource:
    """Preview adapter that reuses decoded frames from an already-running ElevatorMonitor."""

    def __init__(self, monitor, settings: Optional[LivePreviewSettings] = None):
        self.elevator_id = getattr(monitor, "elevator_id", "")
        self.stream_url = getattr(getattr(monitor, "config", None), "rtsp_url", "")
        self._monitor = monitor
        self._settings = settings or LivePreviewSettings.build()
        self.preview_cache = getattr(monitor, "preview_cache", None) or PreviewCache()
        self._condition = threading.Condition()
        self._consumer_count = 0

    def acquire(self, target_fps: Optional[int] = None) -> None:
        with self._condition:
            self._consumer_count += 1

    def release(self, target_fps: Optional[int] = None) -> None:
        with self._condition:
            self._consumer_count = max(0, self._consumer_count - 1)

    def wait_for_frame(
        self,
        last_marker=None,
        timeout_seconds: float = 2.0,
        *,
        copy: bool = False,
    ) -> Tuple[object, Optional[int]]:
        waiter = getattr(self._monitor, "wait_for_preview_frame", None)
        if callable(waiter):
            return waiter(last_marker, timeout_seconds=timeout_seconds, copy=copy)
        preview = getattr(self._monitor, "preview_sample", None)
        if callable(preview):
            frame, marker = preview()
            if frame is not None and copy:
                frame = frame.copy()
            return frame, marker
        return None, last_marker

    def get_encoded_jpeg(
        self,
        frame,
        marker: Optional[int],
        encode_fn: Callable[..., Tuple[object, object]],
        *,
        max_width: Optional[int],
        quality: int,
    ) -> Optional[bytes]:
        if frame is None:
            return None
        buffer, _ = self.preview_cache.encode(
            marker,
            frame,
            encode_fn,
            max_width=max_width,
            quality=quality,
        )
        return buffer.tobytes() if buffer is not None else None

    def get_status(self) -> Dict[str, object]:
        running = bool(getattr(self._monitor, "is_running", lambda: False)())
        return {
            "elevator_id": self.elevator_id,
            "stream_url": self.stream_url,
            "state": "running" if running else "stopped",
            "consumer_count": self._consumer_count,
            "shared_monitor_stream": True,
            "target_fps": self._settings.target_fps,
            "max_width": self._settings.max_width,
            "quality": self._settings.quality,
        }


class LivePreviewManager:
    """Owns live preview sources keyed by elevator id."""

    def __init__(self, *, capture_factory: Optional[CaptureFactory] = None):
        self._capture_factory = capture_factory
        self._lock = threading.Lock()
        self._sources: Dict[str, LivePreviewSource] = {}

    def get_source(
        self,
        elevator_id: str,
        stream_url: str,
        settings: Optional[LivePreviewSettings] = None,
    ) -> LivePreviewSource:
        normalized_url = str(stream_url or "").strip()
        if not normalized_url:
            raise ValueError("stream_url_required")

        next_settings = settings or LivePreviewSettings.build()
        with self._lock:
            existing = self._sources.get(elevator_id)
            if existing and existing.stream_url == normalized_url:
                existing.update_settings(next_settings)
                return existing

            if existing:
                existing.stop()

            source = LivePreviewSource(
                elevator_id=elevator_id,
                stream_url=normalized_url,
                settings=next_settings,
                capture_factory=self._capture_factory,
            )
            self._sources[elevator_id] = source
            return source

    def stop_source(self, elevator_id: str) -> None:
        with self._lock:
            source = self._sources.pop(elevator_id, None)
        if source:
            source.stop()

    def stop_all(self) -> None:
        with self._lock:
            sources = list(self._sources.values())
            self._sources.clear()
        for source in sources:
            source.stop()

    def get_status(self, elevator_id: str) -> Optional[Dict[str, object]]:
        with self._lock:
            source = self._sources.get(elevator_id)
        return source.get_status() if source else None
