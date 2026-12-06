# Floor Display Motion Fusion Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a floor-display ROI and lightweight display-change signal so stop/running judgments become less sensitive to passenger motion inside the cab.

**Architecture:** Keep the current FastAPI + OpenCV pipeline and add one new auxiliary signal path inside `ElevatorMonitor`. The monitor will track whether the floor-display ROI is visible, whether it changed recently, and how long it has remained stable; the state machine will then use that signal to dampen false running detections while preserving the existing door and people logic.

**Tech Stack:** Python 3.12, FastAPI, OpenCV, Pytest

---

### Task 1: Save and load `floor_display` ROI end-to-end

**Files:**
- Modify: `backend/services/elevator_service.py`
- Test: `tests/backend/test_delivery_smoke_flow.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing tests**

- Add a test proving elevator update/save accepts `roi.type == "floor_display"`
- Add a test proving `ElevatorService.start_monitor()` forwards `floor_display` ROI into the monitor

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because the new ROI type is ignored during monitor startup.

**Step 3: Write minimal implementation**

- Add `set_floor_display_roi(...)` to `ElevatorMonitor`
- In `ElevatorService.start_monitor()`, map `floor_display` ROIs into the monitor

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

### Task 2: Extract floor-display visibility/change/stability signals

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing test**

- Add a test proving the monitor reports:
  - `visible`
  - `changed`
  - `changed_recently`
  - `stable_seconds`
for a configured floor-display ROI

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because no floor-display stats exist yet.

**Step 3: Write minimal implementation**

- Add monitor fields to cache the previous normalized floor-display patch
- Add a lightweight `_detect_floor_display_signal(frame, delta_seconds)` helper
- Store the result under `stats["floor_display"]`

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

### Task 3: Fuse floor-display signal into run/stop judgment

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Modify: `backend/core/state_machine.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing tests**

- Add a test proving passenger-only motion does not force `is_moving=True` when:
  - door is closed
  - floor display is visible
  - floor display is stable
- Add a test proving recent floor-display change can support movement judgment even when general flow is weak

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because movement is currently driven only by the motion detector.

**Step 3: Write minimal implementation**

- Add a small movement fusion helper in `ElevatorMonitor`
- Use floor-display stability to suppress obvious false-running cases
- Use recent floor-display changes as an auxiliary movement signal, not a hard override

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

### Task 4: Expose diagnostic output for field tuning

**Files:**
- Modify: `backend/services/elevator_service.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing test**

- Add a test proving runtime stats returned to the service layer include `floor_display` diagnostics

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because the service layer does not yet expose the new signal.

**Step 3: Write minimal implementation**

- Include `floor_display` in the status payload emitted from the service

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

### Task 5: Run regression verification

**Files:**
- Modify: `tests/backend/test_delivery_smoke_flow.py`
- Modify: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Run targeted backend tests**

Run: `pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

**Step 2: Run full backend regression**

Run: `pytest tests/backend -q --basetemp .pytest_tmp`

**Step 3: Record remaining risks**

- Some cameras may not capture the floor display consistently
- This is still a lightweight change detector, not OCR
- Audio-out and real WeChat delivery remain separate capability gaps
