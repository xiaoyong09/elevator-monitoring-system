"""OpenCV compatibility helpers for the monitoring runtime.

The project is intentionally conservative about OpenCV boundaries: video I/O
and DNN model loading go through this module so OpenCV 4.x and 5.x behavior
differences stay out of the business detectors.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


@dataclass(frozen=True)
class CaptureSettings:
    open_timeout_msec: int = 3000
    read_timeout_msec: int = 1000
    buffer_size: int = 1

    @classmethod
    def build(
        cls,
        *,
        open_timeout_msec: int | None = None,
        read_timeout_msec: int | None = None,
        buffer_size: int | None = None,
    ) -> "CaptureSettings":
        return cls(
            open_timeout_msec=_bounded_int(open_timeout_msec, default=3000, lower=500, upper=30000),
            read_timeout_msec=_bounded_int(read_timeout_msec, default=1000, lower=200, upper=10000),
            buffer_size=_bounded_int(buffer_size, default=1, lower=1, upper=8),
        )


@dataclass(frozen=True)
class CaptureAttempt:
    backend: Optional[int]
    ffmpeg_options: str = ""


_DNN_ENGINE_ENV = "OPENCV_FORCE_DNN_ENGINE"
_FFMPEG_OPTIONS_ENV = "OPENCV_FFMPEG_CAPTURE_OPTIONS"
_DNN_ENGINE_VALUES = {
    "classic": "1",
    "legacy": "1",
    "opencv4": "1",
    "new": "2",
    "opencv5": "2",
    "auto": "3",
    "ort": "4",
    "onnxruntime": "4",
}


def build_capture_attempts(url: str, *, vendor_hint: str = "") -> list[CaptureAttempt]:
    normalized = str(url or "").strip().lower()
    vendor = normalize_capture_vendor_hint(url, explicit_vendor=vendor_hint)
    ffmpeg_backend = getattr(cv2, "CAP_FFMPEG", None)
    attempts: list[CaptureAttempt] = []

    def add(backend: Optional[int], ffmpeg_options: str = "") -> None:
        attempt = CaptureAttempt(backend=backend, ffmpeg_options=ffmpeg_options)
        if (backend is None or isinstance(backend, int)) and attempt not in attempts:
            attempts.append(attempt)

    if normalized.startswith("rtsp://") and ffmpeg_backend is not None:
        add(ffmpeg_backend, "rtsp_transport;tcp")
        if vendor in {"ezviz", "hikvision", "dahua"}:
            add(ffmpeg_backend, "rtsp_transport;udp")

    if not normalized.startswith("rtsp://") or not attempts:
        add(None, "")

    return attempts


def normalize_capture_vendor_hint(url: str, *, explicit_vendor: str = "") -> str:
    vendor = str(explicit_vendor or "").strip().lower()
    if vendor:
        return vendor

    normalized = str(url or "").strip().lower()
    if normalized.startswith("ezopen://") or "ys7" in normalized or "ezviz" in normalized:
        return "ezviz"
    if "/streaming/channels/" in normalized or "hikvision" in normalized:
        return "hikvision"
    if "/cam/realmonitor" in normalized or "dahua" in normalized:
        return "dahua"
    return "unknown"


def create_video_capture(
    url: str,
    *,
    settings: CaptureSettings | None = None,
    backend: Optional[int] = None,
    ffmpeg_options: str = "",
):
    capture_settings = settings or CaptureSettings()
    open_params = build_capture_open_params(capture_settings)
    previous_options = os.environ.get(_FFMPEG_OPTIONS_ENV)
    try:
        if ffmpeg_options:
            os.environ[_FFMPEG_OPTIONS_ENV] = ffmpeg_options
        else:
            os.environ.pop(_FFMPEG_OPTIONS_ENV, None)

        if backend is None:
            return cv2.VideoCapture(url)
        if open_params:
            try:
                return cv2.VideoCapture(url, backend, open_params)
            except TypeError:
                pass
        try:
            return cv2.VideoCapture(url, backend)
        except TypeError:
            return cv2.VideoCapture(url)
    finally:
        if previous_options is None:
            os.environ.pop(_FFMPEG_OPTIONS_ENV, None)
        else:
            os.environ[_FFMPEG_OPTIONS_ENV] = previous_options


def build_capture_open_params(settings: CaptureSettings) -> list[int]:
    params: list[int] = []
    for prop_name, value in (
        ("CAP_PROP_OPEN_TIMEOUT_MSEC", settings.open_timeout_msec),
        ("CAP_PROP_READ_TIMEOUT_MSEC", settings.read_timeout_msec),
    ):
        prop = getattr(cv2, prop_name, None)
        if prop is not None:
            params.extend([int(prop), int(value)])
    return params


def apply_capture_tuning(capture, settings: CaptureSettings) -> None:
    for prop_name, value in (
        ("CAP_PROP_BUFFERSIZE", settings.buffer_size),
        ("CAP_PROP_OPEN_TIMEOUT_MSEC", settings.open_timeout_msec),
        ("CAP_PROP_READ_TIMEOUT_MSEC", settings.read_timeout_msec),
    ):
        prop = getattr(cv2, prop_name, None)
        if prop is None:
            continue
        setter = getattr(capture, "set", None)
        if not callable(setter):
            continue
        try:
            setter(prop, value)
        except Exception:
            continue


def is_capture_opened(capture) -> bool:
    is_opened = getattr(capture, "isOpened", None)
    if callable(is_opened):
        try:
            return bool(is_opened())
        except Exception:
            return False
    return capture is not None


def release_capture(capture) -> None:
    release = getattr(capture, "release", None)
    if callable(release):
        try:
            release()
        except Exception:
            pass


def read_capture_size(capture, *, frame=None) -> tuple[int, int]:
    width = _capture_prop_int(capture, getattr(cv2, "CAP_PROP_FRAME_WIDTH", None))
    height = _capture_prop_int(capture, getattr(cv2, "CAP_PROP_FRAME_HEIGHT", None))
    if (width <= 0 or height <= 0) and frame is not None:
        shape = getattr(frame, "shape", None) or ()
        if len(shape) >= 2:
            height = int(shape[0] or 0)
            width = int(shape[1] or 0)
    return width, height


def load_onnx_net(model_path: str, *, engine: str = "auto"):
    normalized = normalize_dnn_engine(engine)
    previous = os.environ.get(_DNN_ENGINE_ENV)
    try:
        env_value = _DNN_ENGINE_VALUES.get(normalized)
        if env_value is None:
            os.environ.pop(_DNN_ENGINE_ENV, None)
        else:
            os.environ[_DNN_ENGINE_ENV] = env_value
        # Windows OpenCV file APIs cannot reliably open Chinese paths.
        # Loading the bytes also works when a deployment root contains Unicode.
        if not str(model_path).isascii() and Path(model_path).is_file():
            return cv2.dnn.readNetFromONNX(np.frombuffer(Path(model_path).read_bytes(), dtype=np.uint8))
        return cv2.dnn.readNetFromONNX(model_path)
    finally:
        if previous is None:
            os.environ.pop(_DNN_ENGINE_ENV, None)
        else:
            os.environ[_DNN_ENGINE_ENV] = previous


def normalize_dnn_engine(engine: str | None) -> str:
    normalized = str(engine or "auto").strip().lower()
    return normalized if normalized in _DNN_ENGINE_VALUES else "auto"


def get_opencv_runtime_info() -> dict[str, str]:
    return {
        "version": str(getattr(cv2, "__version__", "")),
        "dnn_engine_env": str(os.environ.get(_DNN_ENGINE_ENV, "")),
    }


def _capture_prop_int(capture, prop) -> int:
    if capture is None or prop is None:
        return 0
    getter = getattr(capture, "get", None)
    if not callable(getter):
        return 0
    try:
        value = float(getter(prop))
    except Exception:
        return 0
    if not math.isfinite(value) or value <= 0:
        return 0
    return int(value)


def _bounded_int(value, *, default: int, lower: int, upper: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(lower, min(upper, number))
