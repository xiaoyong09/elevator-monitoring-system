from __future__ import annotations

import json
from pathlib import Path
import sys

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.utils.opencv_compat import (
    CaptureSettings,
    build_capture_open_params,
    build_capture_attempts,
    get_opencv_runtime_info,
    normalize_dnn_engine,
)


def main() -> int:
    image = np.zeros((32, 48, 3), dtype=np.uint8)
    cv2.rectangle(image, (4, 4), (20, 20), (255, 255, 255), -1)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (16, 16), interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), 70])

    settings = CaptureSettings.build(open_timeout_msec=2500, read_timeout_msec=1200)
    payload = {
        **get_opencv_runtime_info(),
        "python": sys.version.split()[0],
        "resize_shape": list(resized.shape),
        "jpeg_encoded": bool(ok and encoded is not None and len(encoded) > 0),
        "capture_open_params": build_capture_open_params(settings),
        "rtsp_attempts": [
            {"backend": attempt.backend, "ffmpeg_options": attempt.ffmpeg_options}
            for attempt in build_capture_attempts("rtsp://127.0.0.1:8554/test")
        ],
        "dnn_engines": {
            name: normalize_dnn_engine(name)
            for name in ("auto", "classic", "new", "ort", "invalid")
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
