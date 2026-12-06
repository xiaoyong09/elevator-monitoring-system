# Detection Validation Hardening Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add measurable alarm validation metrics and harden the first-stage door and occupant detection heuristics.

**Architecture:** Keep the existing FastAPI/OpenCV/Vue deployment model. Improve validation as a standalone script, stabilize door threshold behavior inside the detector, and add occupant confidence scoring inside `ElevatorMonitor` without changing public API contracts.

**Tech Stack:** Python, pytest, OpenCV, NumPy, existing FastAPI backend test suite

---

### Task 1: Extend Validation Metrics

**Files:**
- Modify: `scripts/validation_summary.py`
- Modify: `tests/backend/test_validation_summary.py`

**Step 1: Write the failing test**

Add assertions that a mixed manifest reports:

- `precision`
- `accuracy`
- `false_negative_rate`
- positive and negative sample counts
- sample-count warning for small manifests

**Step 2: Run test to verify it fails**

Run:

```powershell
pytest tests/backend/test_validation_summary.py -q --basetemp .pytest_tmp_detection
```

Expected: FAIL because the new fields do not exist yet.

**Step 3: Implement minimal code**

Update `_empty_stats()` and `_attach_rates()` to compute the new fields. Add simple warning logic in `summarize_manifest()` based on per-bucket sample counts.

**Step 4: Run test to verify it passes**

Run the same pytest command and expect PASS.

### Task 2: Stabilize Door Thresholds Outside Calibration

**Files:**
- Modify: `backend/core/door_detector.py`
- Modify: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing tests**

Add tests that:

- Call `AdaptiveDoorDetector.detect(frame, calibrate=False)` enough times to fill history and assert the threshold does not change.
- Call `AdaptiveDoorDetector.detect(frame, calibrate=True)` enough times and assert the threshold can update.

**Step 2: Run tests to verify they fail**

Run:

```powershell
pytest tests/backend/test_monitor_runtime_regressions.py::test_adaptive_door_detector_keeps_threshold_stable_outside_calibration tests/backend/test_monitor_runtime_regressions.py::test_adaptive_door_detector_updates_threshold_during_calibration -q --basetemp .pytest_tmp_detection
```

Expected: first test FAILS with current runtime threshold drift.

**Step 3: Implement minimal code**

Gate adaptive threshold updates behind `calibrate` or an explicit `runtime_adaptive_threshold` constructor option defaulting to `False`.

**Step 4: Run tests to verify they pass**

Run the same targeted pytest command and expect PASS.

### Task 3: Add Occupant Confidence Scoring

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Modify: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing tests**

Add tests that:

- Flat detection ROI returns `detected=False` with low confidence.
- Textured occupant-like ROI returns `detected=True` with higher confidence.
- `_process_frame()` exposes `people.confidence` and `people.features` in latest stats.

**Step 2: Run tests to verify they fail**

Run:

```powershell
pytest tests/backend/test_monitor_runtime_regressions.py::test_monitor_people_scoring_rejects_flat_empty_roi tests/backend/test_monitor_runtime_regressions.py::test_monitor_people_scoring_accepts_textured_roi tests/backend/test_monitor_runtime_regressions.py::test_monitor_process_frame_reports_people_confidence -q --basetemp .pytest_tmp_detection
```

Expected: FAIL because scoring details do not exist yet.

**Step 3: Implement minimal code**

Add `_score_people(frame) -> dict` and make `_detect_people(frame)` return `score["detected"]`. Store the latest score in `_latest_stats["people"]`.

**Step 4: Run tests to verify they pass**

Run the same targeted pytest command and expect PASS.

### Task 4: Regression Verification

**Files:**
- No production files beyond Tasks 1-3.

**Step 1: Run backend tests**

```powershell
pytest tests/backend -q --basetemp .pytest_tmp_detection
```

Expected: PASS.

**Step 2: Run frontend build**

```powershell
cd frontend
npm.cmd run build
```

Expected: PASS.

**Step 3: Report changed files and residual risks**

Mention that recognition-rate claims still require real labeled field samples.
