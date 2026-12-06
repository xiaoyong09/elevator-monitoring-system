# Field Feedback Stability Hardening Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Ship the confirmed field-feedback stability fixes and package a validated installer.

**Architecture:** Keep the core detection pipeline intact, add bounded fallback behavior around video evidence and operator actions, and add conservative door-block second confirmation. Frontend fixes are small utilities plus view integration; backend fixes are localized to monitor/state-machine/API contracts.

**Tech Stack:** FastAPI, OpenCV, pytest, Vue 3, Pinia, Vite, Vitest, existing Windows packaging scripts.

---

### Task 1: Snapshot fallback and metadata

**Files:**
- Modify: `backend/api/elevators.py`
- Test: `tests/backend/test_elevator_api_contract.py`

**Steps:**
1. Add a failing API test that a stale cached frame can be downloaded when `include_stale=true`.
2. Run the target pytest and confirm it fails.
3. Update the snapshot endpoint to accept `include_stale`, call `get_latest_frame(include_stale=True)` when requested, and attach frame timing headers when diagnostics include them.
4. Re-run the target pytest.

### Task 2: Door-block second confirmation

**Files:**
- Modify: `backend/core/state_machine.py`
- Modify: `backend/core/elevator_monitor.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Steps:**
1. Add failing tests for suppressing a door-block alarm while passenger flow is detected and emitting after the quiet confirmation period.
2. Run the target pytest and confirm the new tests fail.
3. Add state-machine support for `door_block_suppressed` and monitor-side suppression based on occupancy and flow.
4. Re-run the target pytest.

### Task 3: ROI canvas alignment

**Files:**
- Modify: `frontend/src/composables/useRoiCanvas.js`
- Test: `frontend/src/composables/useRoiCanvas.test.js`

**Steps:**
1. Add a failing test showing the canvas is positioned over a centered image.
2. Run the target Vitest and confirm it fails.
3. Use displayed image bounds and the offset parent to set canvas width, height, left, and top.
4. Re-run the target Vitest.

### Task 4: Frontend bounded downloads and alarm action refresh

**Files:**
- Create: `frontend/src/utils/fileDownload.js`
- Create: `frontend/src/utils/fileDownload.test.js`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/AlarmList.vue`
- Modify: `frontend/src/stores/alarm.js`

**Steps:**
1. Add failing tests for appending a temporary download link and delaying URL revocation.
2. Run the target Vitest and confirm it fails.
3. Implement the helper, update snapshot download to use timeout plus `include_stale=true`, and make alarm action refresh non-blocking.
4. Re-run frontend tests.

### Task 5: Verification and packaging

**Files:**
- Use existing deployment scripts under `deploy/windows`
- Output under `dist` and/or `output/delivery`

**Steps:**
1. Run targeted backend tests.
2. Run frontend unit tests.
3. Build frontend.
4. Build portable/installer package using the existing Windows scripts.
5. Run packaged smoke checks where supported and report the output paths.
