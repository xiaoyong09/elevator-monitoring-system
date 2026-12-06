# Door Hysteresis And Validation Tooling Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Reduce door-state jitter near the variance threshold and improve validation-manifest data-quality checks.

**Architecture:** Keep the current OpenCV variance detector and validation CLI. Add hysteresis as optional detector state, expose detector diagnostics through existing runtime stats, and extend the validation summary output with manifest warnings.

**Tech Stack:** Python, pytest, OpenCV, NumPy

---

### Task 1: Add Door Hysteresis

**Files:**
- Modify: `backend/core/door_detector.py`
- Modify: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write failing tests**

Add tests for:

- Open state remains open when variance is below `variance_threshold` but above `close_threshold`.
- Open state transitions closed when variance stays below `close_threshold`.

**Step 2: Run targeted tests**

```powershell
pytest tests/backend/test_monitor_runtime_regressions.py::test_adaptive_door_detector_uses_hysteresis_before_closing tests/backend/test_monitor_runtime_regressions.py::test_adaptive_door_detector_closes_below_hysteresis_threshold -q --basetemp .pytest_tmp_detection2
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Add `close_threshold_ratio=0.75`, `close_variance_threshold=None`, and use a helper to choose the active threshold based on current door state.

**Step 4: Run targeted tests again**

Expected: PASS.

### Task 2: Expose Door Diagnostics

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Modify: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write failing test**

Assert `_process_frame()` stats include `door.close_threshold`, consecutive counters, and `calibration` for adaptive detectors.

**Step 2: Run targeted test**

```powershell
pytest tests/backend/test_monitor_runtime_regressions.py::test_monitor_process_frame_reports_door_diagnostics -q --basetemp .pytest_tmp_detection2
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Merge `door_detector.get_status()` and `get_calibration_status()` into the existing door stats payload while preserving existing keys.

**Step 4: Run targeted test again**

Expected: PASS.

### Task 3: Validate Manifest Quality

**Files:**
- Modify: `scripts/validation_summary.py`
- Modify: `tests/backend/test_validation_summary.py`

**Step 1: Write failing tests**

Add tests that a manifest with missing `source`, missing expected/predicted fields, and missing files produces `manifest_warnings`.

**Step 2: Run targeted test**

```powershell
pytest tests/backend/test_validation_summary.py -q --basetemp .pytest_tmp_detection2
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Add optional manifest-root-aware warning generation in `summarize_manifest(manifest, manifest_path=None)`. Keep existing callers compatible.

**Step 4: Run targeted test again**

Expected: PASS.

### Task 4: Regression Verification

**Step 1: Run backend tests**

```powershell
pytest tests/backend -q --basetemp .pytest_tmp_detection2
```

Expected: PASS.

**Step 2: Run frontend build**

```powershell
cd frontend
npm.cmd run build
```

Expected: PASS.
