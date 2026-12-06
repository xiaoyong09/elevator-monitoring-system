# Field Test Hardening Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Fix the approved `P0 -> P1 -> P2` field issues in a way that hardens long-run stability instead of only patching symptoms.

**Architecture:** Keep the current single-machine FastAPI + Vue + SQLite + OpenCV architecture. Add targeted hardening in three places: SQLite concurrency protection and recovery serialization for `P0`, trigger-time evidence capture and stats recovery for `P1`, and operator-facing capability/baseline guidance for `P2`.

**Tech Stack:** Python 3.12, FastAPI, SQLite, OpenCV, Vue 3, Pinia, Pytest, Vitest

---

### Task 1: Harden SQLite access for long-running stability

**Files:**
- Modify: `backend/services/database.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing tests**

- Add a test proving new connections apply `busy_timeout` and `WAL`
- Add a test proving overlapping writes do not fail the service with lock-related errors

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because the database layer currently uses a plain `sqlite3.connect(...)` with no runtime hardening.

**Step 3: Write minimal implementation**

- Centralize SQLite connection setup in `DatabaseService`
- Apply `journal_mode=WAL`, `busy_timeout`, and `foreign_keys=ON`
- Add a minimal write-serialization or controlled retry path for write operations

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

### Task 2: Serialize and coalesce frontend monitor recovery

**Files:**
- Modify: `frontend/src/utils/monitorRecovery.js`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Test: `frontend/src/utils/monitorRecovery.test.js`

**Step 1: Write the failing tests**

- Add a test proving overlapping recovery requests keep the latest context
- Add a test proving a follow-up recovery runs after the in-flight recovery finishes
- Add a test proving forced preview refresh is not lost when merged behind a normal recovery

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run frontend/src/utils/monitorRecovery.test.js`

Expected: FAIL because the current runner only deduplicates and drops later intent.

**Step 3: Write minimal implementation**

- Change `createMonitorRecoveryRunner` into a single-flight plus trailing-rerun queue
- Merge the latest recovery context while one run is active
- Update `ElevatorDetail.vue` to consume the new runner and ignore stale recovery write-backs

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run frontend/src/utils/monitorRecovery.test.js`

### Task 3: Make detail-page data loading fail soft instead of failing hard

**Files:**
- Modify: `frontend/src/stores/elevator.js`
- Modify: `frontend/src/stores/workOrder.js`
- Modify: `frontend/src/stores/assignee.js`
- Possibly modify: `frontend/src/views/ElevatorDetail.vue`

**Step 1: Write the failing tests**

- Add or extend store-level tests proving request failures return controlled fallback values instead of leaving the page in a broken state

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run frontend/src/utils/monitorRecovery.test.js`

Expected: FAIL or incomplete coverage because request failures are not consistently normalized.

**Step 3: Write minimal implementation**

- Normalize errors in list/detail store calls
- Return safe defaults for read paths
- Ensure page-level code handles failed reads without crashing or partially breaking the UI

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run frontend/src/utils/monitorRecovery.test.js`

### Task 4: Capture trigger-time evidence instead of only the latest frame

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Modify: `backend/services/elevator_service.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`
- Test: `tests/backend/test_alarm_snapshot_api.py`
- Test: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing tests**

- Add a test proving the monitor keeps a small timestamped frame buffer
- Add a test proving alarm snapshot attachment prefers the frame nearest the trigger time
- Add a test proving fallback still works when the buffer has no matching frame

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_alarm_snapshot_api.py tests/backend/test_work_order_flow.py -q --basetemp .pytest_tmp`

Expected: FAIL because alarm snapshots currently always use `get_latest_frame()`.

**Step 3: Write minimal implementation**

- Add a small ring buffer of recent frames with capture timestamps to `ElevatorMonitor`
- Expose a lookup helper for nearest trigger-time frame
- Update `ElevatorService._attach_alarm_snapshot(...)` to prefer buffered evidence and record the source in metadata

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_alarm_snapshot_api.py tests/backend/test_work_order_flow.py -q --basetemp .pytest_tmp`

### Task 5: Recover real-time stats across warmup and restart

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/api/elevators.py`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Test: `tests/backend/test_monitor_runtime_regressions.py`
- Test: `tests/backend/test_monitor_diagnostics_api.py`

**Step 1: Write the failing tests**

- Add a test proving the service caches the most recent valid stats
- Add a test proving `get_elevator_stats()` returns recovered stats during warmup/restart with explicit recovery markers
- Add a test proving diagnostics/stats consumers can distinguish `live` vs `recovering`

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

Expected: FAIL because stats currently disappear whenever the monitor has restarted but not stabilized.

**Step 3: Write minimal implementation**

- Cache the latest valid stats and timestamp in the monitor or service layer
- Return recovered stats with explicit state markers such as `warming_up`, `recovering`, and `live`
- Update the detail page to show recovery-state copy instead of leaving the metrics area blank

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

### Task 6: Add explicit voice preflight messaging

**Files:**
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/utils/voiceTestFeedback.js`
- Test: `frontend/tests/voiceTestFeedbackBlockers.test.js`
- Test: `tests/backend/test_config_voice_api.py`

**Step 1: Write the failing tests**

- Add a frontend test proving the UI can distinguish:
  - local speaker validation
  - camera talkback validation
  - capability-only blocked path
- Add a backend or integration expectation proving the selected elevator context still flows into voice diagnostics

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

Run: `npm.cmd test -- --run frontend/tests/voiceTestFeedbackBlockers.test.js`

Expected: FAIL because the current flow explains blockers after the test call, but does not clearly pre-announce the validation path.

**Step 3: Write minimal implementation**

- Add preflight copy to `Settings.vue` before the operator clicks test
- Extend `buildVoiceTestFeedback(...)` so the UI can clearly render the selected validation path and missing prerequisites

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_config_voice_api.py -q --basetemp .pytest_tmp`

Run: `npm.cmd test -- --run frontend/tests/voiceTestFeedbackBlockers.test.js`

### Task 7: Track door-baseline retest status after threshold or ROI changes

**Files:**
- Modify: `backend/models/elevator.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `frontend/src/views/ElevatorConfig.vue`
- Possibly modify: `frontend/src/utils/calibrationSummary.js`
- Test: `tests/backend/test_monitor_diagnostics_api.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing tests**

- Add a test proving door-baseline retest becomes required when:
  - `door_variance_threshold` changes
  - `door_stable_time` changes
  - door ROI changes
- Add a test proving the updated retest status is persisted and returned to the config/detail UI

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_diagnostics_api.py tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because the system currently stores calibration output but has no retest status concept.

**Step 3: Write minimal implementation**

- Extend `ElevatorCalibration` or the persisted calibration record with lightweight retest status fields
- Mark retest as required when door-critical parameters or ROI change
- Add a small confirmation path in `ElevatorConfig.vue` to record that door baseline retest has been completed

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_monitor_diagnostics_api.py tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

### Task 8: Run full ordered verification

**Files:**
- Modify: `tests/backend/test_monitor_runtime_regressions.py`
- Modify: `tests/backend/test_monitor_diagnostics_api.py`
- Modify: `tests/backend/test_config_voice_api.py`
- Modify: `frontend/src/utils/monitorRecovery.test.js`
- Modify: `frontend/tests/voiceTestFeedbackBlockers.test.js`

**Step 1: Run targeted backend verification**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_monitor_diagnostics_api.py tests/backend/test_config_voice_api.py tests/backend/test_alarm_snapshot_api.py tests/backend/test_work_order_flow.py -q --basetemp .pytest_tmp`

**Step 2: Run targeted frontend verification**

Run: `npm.cmd test -- --run frontend/src/utils/monitorRecovery.test.js frontend/tests/voiceTestFeedbackBlockers.test.js`

**Step 3: Run build verification**

Run: `npm.cmd run build`

**Step 4: Record remaining risks**

- Source-side network and RTSP quality can still affect end-to-end latency
- Camera-side talkback remains constrained by vendor, NVR, SDK, or cloud-platform capability
- SQLite remains suitable for the current single-machine deployment, but is still not a high-concurrency database
