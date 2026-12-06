# Detection Validation Hardening Design

## Goal

Improve the first-stage reliability of the elevator trapped-person and door-block workflows without changing the deployment model or introducing a heavy ML dependency. The work focuses on making accuracy measurable, stabilizing door-state calibration, and making occupant detection more explainable.

## Current Situation

The current system has a complete monitoring pipeline:

1. RTSP frame ingestion.
2. Door ROI variance detection.
3. Optical-flow based motion detection.
4. Lightweight occupant detection inside the detection ROI.
5. State machine transitions into `SUSPECT`, `ALARM`, or door-block events.
6. Alarm persistence and snapshot capture.

The engineering shell is mature enough for pilot use, but the repository does not contain a real labeled validation set. Existing alarm rows are synthetic smoke records, so the current recognition rate and false alarm rate cannot be claimed from project evidence. The first improvement must therefore strengthen the measurement loop before larger algorithm changes.

## Recommended Approach

Use a low-risk, test-first hardening pass:

- Extend `scripts/validation_summary.py` so pilot teams can compute precision, recall, accuracy, false positive rate, false negative rate, and sample-count warnings from labeled manifests.
- Prevent `AdaptiveDoorDetector` from changing the door variance threshold during ordinary runtime unless calibration/adaptive mode is explicitly enabled.
- Replace the opaque `std > 5.0` occupant heuristic with a small confidence scoring helper that combines ROI texture, edge density, foreground change, and ROI validity. Keep the existing boolean API intact while surfacing confidence and feature details in runtime stats.

## Data Flow

The runtime flow remains:

`ElevatorMonitor._process_frame()` -> door detector -> motion detector -> occupant scoring -> floor display fusion -> state machine -> alarm callbacks.

The only behavior changes are:

- Door thresholds are stable in non-calibration operation.
- Occupant status is derived from a confidence score instead of a single standard-deviation threshold.
- Runtime stats include `people.confidence` and `people.features` for diagnostics.

## Error Handling

- Invalid or missing detection ROI returns `detected=False` and confidence `0.0`.
- Empty ROI returns `detected=False` and records an explanatory reason.
- Validation summaries preserve `None` for rates that cannot be computed because the required positive or negative sample class is absent.
- Sample warnings clearly state when a manifest is too small for credible field claims.

## Testing

Use TDD for each behavior:

- Validation summary computes new rates and sample warnings.
- Door detector does not update thresholds during non-calibration detection.
- Door detector still updates thresholds during calibration.
- Occupant scoring differentiates a flat empty ROI from a textured occupant-like ROI.
- Monitor stats expose occupant confidence and features while preserving the state-machine boolean input.

## Deferred Work

This pass does not add YOLO/ONNX person detection, door-magnetic sensors, elevator controller integration, or video clip capture. Those are better second-stage changes once the validation manifest process is in use.
