# Supervision YOLO Vision Integration Design

## Goal

Add an optional Roboflow Supervision and Ultralytics YOLO path to the existing AI vision review pipeline so the elevator monitor can detect people and retained objects inside the cabin ROI, track targets over time, and generate annotated evidence without replacing the current rule-based detection path.

## Current Fit

The backend already has a low-frequency asynchronous AI review component in `backend/core/ai_vision_detector.py`. The monitor calls it from `ElevatorMonitor._score_people()` and fuses the result in `_fuse_occupancy_score()`. This is the correct insertion point because model inference is optional, bounded by a one-item queue, and does not block RTSP frame processing.

## Architecture

The first implementation adds a new backend value, `ultralytics_yolo`, beside the current `opencv_dnn_onnx` backend.

Frame flow:

1. `ElevatorMonitor` crops the configured detection ROI.
2. `AIVisionDetector` runs the configured backend asynchronously.
3. The YOLO backend returns a normalized detection list.
4. Optional Supervision integration converts YOLO boxes into a common post-processing shape for ROI filtering, counting, and later annotation/tracking.
5. `_fuse_occupancy_score()` keeps the existing rule-first behavior and only promotes to `person` when AI confidence crosses the configured threshold.

## Detection Result Contract

The AI detector continues returning the existing payload keys:

- `status`
- `state`
- `detected`
- `confidence`
- `reason`
- `detections`
- `target_count`
- `inference_ms`
- `roi`

Each item in `detections` uses:

- `class_id`
- `label`
- `confidence`
- `box`: `{ "x": int, "y": int, "width": int, "height": int }`

The first phase keeps the existing `person` result semantics. Object state and tracking can be added after the model backend is stable.

## Dependency Strategy

`ultralytics` and `supervision` are optional dependencies. If they are missing, the backend must fail gracefully with an `inference_error`/`unsupported_backend` style status instead of crashing application import or disabling the whole monitor process.

The packaged default remains `opencv_dnn_onnx` and AI review remains disabled unless explicitly configured.

## Phases

### Phase 1: Backend Adapter

- Add `ultralytics_yolo` support.
- Lazy import `ultralytics.YOLO`.
- Normalize YOLO result boxes into the existing detection format.
- Keep tests deterministic by injecting a fake YOLO model factory.
- Add preflight support so the settings API recognizes the backend.

### Phase 2: Supervision Post-Processing

- Lazy import `supervision`.
- Convert detections to `sv.Detections`.
- Add cabin ROI filtering where needed.
- Prepare annotated frame rendering for alarm evidence.

### Phase 3: Tracking and Stay Time

- Add optional ByteTrack target IDs.
- Track per-target stay duration inside the cabin ROI.
- Promote person/object states only after configured dwell thresholds.

### Phase 4: SAM-Assisted Calibration

Use SAM outside the real-time path to help generate cabin ROI, door ROI, and mask regions during field calibration.

## Rollback

Rollback is configuration-only for Phase 1: set `ai_vision_backend` back to `opencv_dnn_onnx` or disable `ai_vision_enabled`. The monitor already recreates its AI detector when system configuration is applied.
