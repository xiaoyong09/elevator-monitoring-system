# Door Hysteresis And Validation Tooling Design

## Goal

Continue improving the pilot-readiness path by making door-state detection less jittery near its threshold and making alarm-validation manifests easier to check before field reports use them.

## Recommended Approach

Use a second low-risk hardening pass:

- Add hysteresis to `DoorDetector` and `AdaptiveDoorDetector`: a higher threshold confirms opening, while a lower threshold confirms closing. This reduces rapid open/closed flips when the door ROI variance sits close to the threshold.
- Expose door detector diagnostics in monitor stats: threshold, close threshold, consecutive counters, and calibration state where available.
- Extend `scripts/validation_summary.py` with manifest validation warnings for missing sample IDs, missing source files, missing `expected`/`predicted` fields, and invalid alarm types.

## Alternatives Considered

1. Add a full door-state classifier now. This could improve accuracy, but it needs labeled door-open/closed/half-open samples first.
2. Add sensor or controller integration now. This is more reliable than video, but it depends on field hardware and vendor protocols.
3. Add hysteresis and validation tooling now. This is the best next step because it lowers operational noise and improves the evidence loop with minimal deployment risk.

## Data Flow

Door detection remains variance and edge based. The difference is that:

- If the current confirmed state is closed, the detector requires `variance > open_threshold` to start confirming open.
- If the current confirmed state is open, the detector requires `variance <= close_threshold` to start confirming closed.
- The default close threshold is derived from `variance_threshold * close_threshold_ratio`.

Validation summary remains a standalone script. It reads a manifest, computes confusion-matrix metrics, and now attaches data-quality warnings.

## Testing

Use TDD to cover:

- Door hysteresis keeps an already-open door open when variance drops slightly below the open threshold but stays above the close threshold.
- Door hysteresis confirms closed once variance drops below the close threshold.
- Monitor stats expose the extra door diagnostics.
- Validation summary reports missing sample source files and missing fields.

## Deferred Work

Do not add a deep-learning door classifier or hardware sensor integration in this pass. Those should come after a real validation set exists.
