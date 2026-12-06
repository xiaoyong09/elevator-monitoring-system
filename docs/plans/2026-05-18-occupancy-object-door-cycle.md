# Occupancy Object Door Cycle Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace texture-based trapped-person detection with four-state occupancy detection, create cleanup work orders for cabin objects, and alarm when the elevator door repeatedly opens and closes in a configured time window.

**Architecture:** Add an occupancy detection layer that returns `none`, `object`, `uncertain`, or `person` with confidence and reason. The trapped-person state machine will only accept `person`; `object` will be handled by elevator service as a cleanup work order, and repeated door transitions will be handled as a separate `door_cycle` warning event.

**Tech Stack:** Python backend, OpenCV/Numpy detection logic, FastAPI APIs, SQLite-backed alarm/work-order persistence, Vue frontend diagnostics/config display, pytest/Vitest tests.

---

### Task 1: Four-State Occupancy Detector

**Files:**
- Create: `backend/core/occupancy_detector.py`
- Test: `tests/backend/test_occupancy_detector.py`
- Modify: `backend/core/elevator_monitor.py`

**Steps:**
1. Write failing tests for:
   - Same empty background returns `none`.
   - Static object added to empty cabin returns `object`.
   - Human-like tall moving foreground returns `person`.
   - Masked changes do not count as occupancy.
2. Run `python -m pytest tests/backend/test_occupancy_detector.py -v` and confirm failures.
3. Implement detector with baseline frame, ROI clipping, mask application, foreground contour metrics, static object timing, human-like contour heuristics.
4. Run the detector tests until green.
5. Replace `_score_people()` usage so monitor stores `occupancy` stats and derives legacy `people.detected` only from `state == "person"`.

### Task 2: State Machine Accepts Only Person

**Files:**
- Modify: `backend/core/state_machine.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Steps:**
1. Write failing tests proving `object` and `uncertain` do not enter `SUSPECT`, while `person` does.
2. Run targeted state machine tests and confirm failures.
3. Add `occupancy_state` to `process_frame()` while preserving legacy `has_people` callers.
4. Run targeted tests.

### Task 3: Cabin Object Cleanup Work Order

**Files:**
- Modify: `backend/models/alarm.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/services/work_order_service.py`
- Test: `tests/backend/test_object_cleanup_work_order.py`

**Steps:**
1. Write failing tests for creating one cleanup work order when `object` persists and not duplicating while pending/open.
2. Add `AlarmType.CABIN_OBJECT` and `create_cabin_object_alarm()`.
3. Add monitor callback/event for cabin object detection.
4. Reuse alarm snapshot capture and work order creation with `work_order_type == "cabin_object"`.
5. Run tests.

### Task 4: Door Cycle Alarm

**Files:**
- Modify: `backend/core/state_machine.py`
- Modify: `backend/models/alarm.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/api/elevators.py`
- Test: `tests/backend/test_door_cycle_alarm.py`

**Steps:**
1. Write failing tests for repeated door open/closed transitions within a time window.
2. Add config defaults: `door_cycle_window_seconds`, `door_cycle_count_threshold`, `door_cycle_cooldown`.
3. Track confirmed door state transitions and emit `on_door_cycle`.
4. Persist `AlarmType.DOOR_CYCLE`, snapshot, and work order.
5. Run tests.

### Task 5: Frontend Display

**Files:**
- Modify: `frontend/src/utils/alarmFilters.js`
- Modify: `frontend/src/utils/workOrderStatus.js`
- Modify: `frontend/src/views/AlarmList.vue`
- Modify: `frontend/src/views/WorkOrderList.vue`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Test: relevant `frontend/tests/*.test.js`

**Steps:**
1. Add labels for `cabin_object` and `door_cycle`.
2. Show occupancy diagnostics in elevator detail.
3. Add config fields for door cycle thresholds if needed.
4. Run `npm test` or targeted Vitest tests.

### Task 6: Packaging and Verification

**Files:**
- Build outputs under `dist/`

**Steps:**
1. Run backend targeted tests.
2. Run frontend targeted tests/build.
3. Build portable/installer package with existing deployment scripts.
4. Smoke test the package startup if feasible.
