# OpenCV 5 Migration Notes

The runtime now routes OpenCV-sensitive behavior through `backend.utils.opencv_compat`.
This keeps OpenCV 4.x and 5.x differences out of the monitoring, preview, and
AI review business logic.

## What Changed

- Video capture construction, FFmpeg options, timeout parameters, capture tuning,
  and frame-size fallback now live in `backend/utils/opencv_compat.py`.
- `ElevatorMonitor`, `LivePreviewSource`, and `StreamProbeService` all use the
  shared compatibility layer for RTSP capture.
- OpenCV ONNX loading now supports a configurable DNN engine through
  `ai_vision_dnn_engine`.
- Production dependencies now require `opencv-python>=5.0.0,<6.0.0`.
- `requirements-opencv5.txt` is kept as an explicit OpenCV 5 validation/install
  profile for disposable environments.

## DNN Engine Values

Use `ai_vision_dnn_engine` in `config/system.json`:

- `auto`: let OpenCV choose the default engine.
- `classic`: force the legacy/classic OpenCV DNN engine.
- `new`: force the OpenCV 5 DNN engine.
- `ort`: request the ONNX Runtime engine when the installed OpenCV build supports it.

For first field tests, start with:

```json
{
  "ai_vision_dnn_engine": "classic"
}
```

Then compare detection output and inference latency before trying `auto` or `new`.

## Validation

Verify the active environment first:

```powershell
.\.venv\Scripts\python.exe scripts\verify_opencv_runtime.py
```

The `"version"` field must start with `5.`. To create a separate validation
environment:

```powershell
python -m venv .venv-opencv5
.\.venv-opencv5\Scripts\python.exe -m pip install -r requirements-opencv5.txt -r requirements-dev.txt
.\.venv-opencv5\Scripts\python.exe -m pytest tests\backend\test_opencv_compat.py tests\backend\test_ai_vision_detector.py tests\backend\test_live_preview_service.py tests\backend\test_stream_probe_service.py -q
```

Then run a site smoke test against at least one real RTSP camera before rolling
the build into field use.
