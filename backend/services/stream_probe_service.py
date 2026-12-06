"""Short-lived video stream probe helpers."""

from __future__ import annotations

import queue
import threading
import time
from typing import Any, Callable
from urllib.parse import urlsplit


class StreamProbeService:
    """Probe a single camera stream without starting the monitor loop."""

    def __init__(
        self,
        *,
        capture_factory: Callable[[str], Any] | None = None,
        clock: Callable[[], float] | None = None,
    ):
        self.capture_factory = capture_factory or _build_opencv_capture
        self.clock = clock or time.monotonic

    def probe(self, elevator, *, timeout_seconds: float = 2.0) -> dict:
        start = self.clock()
        elevator_id = str(getattr(elevator, "id", "") or "").strip()
        elevator_name = str(getattr(elevator, "name", "") or elevator_id).strip() or elevator_id
        stream_url = str(getattr(elevator, "rtsp_url", "") or "").strip()

        base = {
            "elevator_id": elevator_id,
            "elevator_name": elevator_name,
        }

        if not stream_url:
            return {
                **base,
                "status": "stream_missing",
                "supported": False,
                "connected": False,
                "first_frame_available": False,
                "elapsed_ms": self._elapsed_ms(start),
                "frame_width": 0,
                "frame_height": 0,
                "summary": "未填写视频流地址",
                "next_action": "先在设备管理中补充视频流地址",
            }

        scheme = urlsplit(stream_url).scheme.lower()
        if scheme != "rtsp":
            return {
                **base,
                "status": "unsupported_scheme",
                "supported": False,
                "connected": False,
                "first_frame_available": False,
                "elapsed_ms": self._elapsed_ms(start),
                "frame_width": 0,
                "frame_height": 0,
                "summary": "当前地址不是本机可直连的视频流",
                "next_action": "先改为摄像头可直连的视频流地址",
            }

        result_queue: queue.Queue[dict] = queue.Queue(maxsize=1)
        worker = threading.Thread(
            target=self._probe_capture_worker,
            args=(stream_url, base, start, result_queue),
            daemon=True,
        )
        worker.start()

        try:
            return result_queue.get(timeout=max(0.1, float(timeout_seconds)))
        except queue.Empty:
            return {
                **base,
                "status": "probe_timeout",
                "supported": True,
                "connected": False,
                "first_frame_available": False,
                "elapsed_ms": self._elapsed_ms(start),
                "frame_width": 0,
                "frame_height": 0,
                "summary": "取流试跑超时",
                "next_action": "检查摄像头网络、账号密码和码流配置",
            }

    def _probe_capture_worker(
        self,
        stream_url: str,
        base: dict,
        start: float,
        result_queue: "queue.Queue[dict]",
    ) -> None:
        result = self._probe_capture(stream_url, base, start)
        try:
            result_queue.put_nowait(result)
        except queue.Full:
            pass

    def _probe_capture(self, stream_url: str, base: dict, start: float) -> dict:
        capture = None
        try:
            capture = self.capture_factory(stream_url)
            is_opened = getattr(capture, "isOpened", None)
            if capture is None or not callable(is_opened) or not is_opened():
                return {
                    **base,
                    "status": "capture_not_open",
                    "supported": True,
                    "connected": False,
                    "first_frame_available": False,
                    "elapsed_ms": self._elapsed_ms(start),
                    "frame_width": 0,
                    "frame_height": 0,
                    "summary": "视频流未打开",
                    "next_action": "先用现场电脑或厂商工具验证地址",
                }

            read = getattr(capture, "read", None)
            ok, frame = read() if callable(read) else (False, None)
            if not ok or frame is None:
                return {
                    **base,
                    "status": "frame_read_failed",
                    "supported": True,
                    "connected": True,
                    "first_frame_available": False,
                    "elapsed_ms": self._elapsed_ms(start),
                    "frame_width": 0,
                    "frame_height": 0,
                    "summary": "已连接但未取得首帧",
                    "next_action": "检查码流编码、分辨率或网络抖动",
                }

            frame_height, frame_width = _read_frame_size(frame)
            return {
                **base,
                "status": "first_frame_ok",
                "supported": True,
                "connected": True,
                "first_frame_available": True,
                "elapsed_ms": self._elapsed_ms(start),
                "frame_width": frame_width,
                "frame_height": frame_height,
                "summary": "已取得首帧",
                "next_action": "可进入下一阶段取流迁移评估",
            }
        except Exception:
            return {
                **base,
                "status": "probe_exception",
                "supported": True,
                "connected": False,
                "first_frame_available": False,
                "elapsed_ms": self._elapsed_ms(start),
                "frame_width": 0,
                "frame_height": 0,
                "summary": "取流试跑异常",
                "next_action": "保留日志并检查运行环境",
            }
        finally:
            release = getattr(capture, "release", None)
            if callable(release):
                release()

    def _elapsed_ms(self, start: float) -> int:
        return int(max(0, (self.clock() - start) * 1000))


def _build_opencv_capture(stream_url: str):
    from ..utils.opencv_compat import (
        CaptureSettings,
        apply_capture_tuning,
        build_capture_attempts,
        create_video_capture,
        is_capture_opened,
        release_capture,
    )

    settings = CaptureSettings.build(open_timeout_msec=2500, read_timeout_msec=1200, buffer_size=1)
    last_capture = None
    for attempt in build_capture_attempts(stream_url):
        if last_capture is not None:
            release_capture(last_capture)
        capture = create_video_capture(
            stream_url,
            settings=settings,
            backend=attempt.backend,
            ffmpeg_options=attempt.ffmpeg_options,
        )
        apply_capture_tuning(capture, settings)
        if is_capture_opened(capture):
            return capture
        last_capture = capture
    return last_capture


def _read_frame_size(frame) -> tuple[int, int]:
    shape = getattr(frame, "shape", None) or ()
    if len(shape) < 2:
        return 0, 0
    return int(shape[0] or 0), int(shape[1] or 0)
