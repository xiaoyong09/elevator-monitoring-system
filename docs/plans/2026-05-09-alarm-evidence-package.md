# Alarm Evidence Package Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add one-click ZIP export for a single alarm’s field evidence from the alarm detail view.

**Architecture:** Keep the API route thin and move package assembly into a dedicated backend service that gathers alarm metadata, local evidence files, related work-order data, and matching audit events. Reuse the existing validation-package ZIP patterns, then add a small frontend download action for the exported blob.

**Tech Stack:** FastAPI, Python `zipfile`, Vue 3, Element Plus, Vitest, Pytest.

---

### Task 1: Backend Package Service Red Tests

**Files:**
- Modify: `tests/backend/test_alarm_snapshot_api.py`
- Modify: `tests/backend/test_audit_logging.py`

**Step 1: Write the failing tests**

Add tests that verify:

- `GET /api/alarms/{alarm_id}/evidence-package.zip` returns a ZIP for an existing alarm
- the ZIP includes `alarm-summary.json`, `alarm-summary.md`, `audit-events.json`, and packaged evidence files
- when a related work order exists, the ZIP includes `work-order.json`
- missing alarms return `404`
- audit reads can be filtered by exact `resource_id`

**Step 2: Run test to verify it fails**

Run:

- `pytest tests/backend/test_alarm_snapshot_api.py tests/backend/test_audit_logging.py -q`

Expected: FAIL because the ZIP route and exact audit filter do not exist yet.

**Step 3: Write minimal implementation**

- Extend audit reading with optional `resource_id`
- Add an alarm evidence packaging service
- Add the ZIP export route in `backend/api/alarms.py`

**Step 4: Run test to verify it passes**

Run:

- `pytest tests/backend/test_alarm_snapshot_api.py tests/backend/test_audit_logging.py -q`

Expected: PASS.

### Task 2: Frontend Helper Red Tests

**Files:**
- Create: `frontend/src/utils/alarmEvidence.test.js`

**Step 1: Write the failing tests**

Add tests that verify:

- package filename generation uses alarm id, type, and occurred time
- package download URL generation points at `/api/alarms/{id}/evidence-package.zip`

**Step 2: Run test to verify it fails**

Run:

- `npm.cmd test -- --run src/utils/alarmEvidence.test.js`

Expected: FAIL because the helpers do not exist yet.

**Step 3: Write minimal implementation**

- Extend `frontend/src/utils/alarmEvidence.js` with package URL and filename helpers

**Step 4: Run test to verify it passes**

Run:

- `npm.cmd test -- --run src/utils/alarmEvidence.test.js`

Expected: PASS.

### Task 3: Alarm Detail Download Wiring

**Files:**
- Modify: `frontend/src/views/AlarmList.vue`

**Step 1: Add the download action**

- add a package download button in the alarm detail evidence section
- fetch the ZIP as a blob
- download it with the helper-generated filename
- show loading and error feedback

**Step 2: Run targeted verification**

Run:

- `npm.cmd test -- --run src/utils/alarmEvidence.test.js`
- `npm.cmd run build`

Expected: PASS.

### Task 4: Full Verification

**Files:**
- No code changes expected.

**Step 1: Backend**

Run:

- `pytest tests/backend/test_alarm_snapshot_api.py tests/backend/test_audit_logging.py tests/backend/test_validation_workbench_api.py -q`

Expected: PASS.

**Step 2: Frontend**

Run:

- `npm.cmd test -- --run`
- `npm.cmd run build`

Expected: PASS.

**Step 3: Browser smoke**

Verify:

- alarm detail dialog shows the package download action
- clicking the action requests `/api/alarms/{id}/evidence-package.zip`
- the response is a ZIP
