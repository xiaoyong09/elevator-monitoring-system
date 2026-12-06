# Ultralytics YOLO / Supervision Optional Backend

The system now supports `ultralytics_yolo` as an optional AI vision backend.

## Usage

Set these fields in system configuration:

```json
{
  "ai_vision_enabled": true,
  "ai_vision_backend": "ultralytics_yolo",
  "ai_vision_model_path": "models/elevator-yolo.pt",
  "ai_vision_input_size": 320,
  "ai_vision_trigger_mode": "candidate",
  "ai_vision_min_interval_seconds": 1.0
}
```

Supported model suffixes:

- `opencv_dnn_onnx`: `.onnx`
- `ultralytics_yolo`: `.pt`, `.onnx`

## Dependencies

The base installer does not force-install Ultralytics or Supervision. Install them only on machines that need this backend:

```bash
pip install ultralytics supervision
```

If `ultralytics` is missing, the detector reports an inference error instead of crashing the monitor process.

## Rollback

To roll back, set `ai_vision_backend` to `opencv_dnn_onnx` or disable `ai_vision_enabled`.
