# Monitor Visibility Recovery Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make the dashboard and detail page recover automatically after sleep, resume, or preview errors without requiring a manual diagnostics refresh.

**Architecture:** Keep the current MJPEG preview and snapshot polling model, but add a lightweight frontend recovery utility and backend no-cache headers so stale media responses are not reused after resume.

**Tech Stack:** Vue 3, Pinia, Vitest, FastAPI, pytest

---

### Task 1: Add failing backend media caching tests

**Files:**
- Modify: `tests/backend/test_monitor_diagnostics_api.py`

**Step 1: Write the failing tests**

- Add one test for snapshot response headers.
- Add one test for preview response headers.

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

Expected: FAIL because the media responses do not yet send anti-cache headers.

### Task 2: Add failing frontend recovery utility tests

**Files:**
- Create: `frontend/src/utils/monitorRecovery.test.js`

**Step 1: Write the failing tests**

- Cover preview refresh decisions after resume and diagnostics recovery.
- Cover deduplication of overlapping recovery calls.

**Step 2: Run tests to verify they fail**

Run: `npm.cmd test -- src/utils/monitorRecovery.test.js`

Expected: FAIL because the helper does not exist yet.

### Task 3: Implement backend anti-cache headers

**Files:**
- Modify: `backend/api/elevators.py`

**Step 1: Add a shared media no-cache header helper**

Use `Cache-Control`, `Pragma`, and `Expires`, and disable proxy buffering when possible.

**Step 2: Apply the headers to snapshot and preview responses**

Keep the existing body/stream behavior unchanged.

**Step 3: Run the backend tests**

Run: `pytest tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

Expected: PASS

### Task 4: Implement frontend recovery helpers

**Files:**
- Create: `frontend/src/utils/monitorRecovery.js`
- Modify: `frontend/src/utils/monitorRecovery.test.js`

**Step 1: Add a recovery runner helper**

Deduplicate overlapping recovery calls so resume events do not stampede the API.

**Step 2: Add preview refresh decision logic**

Return true when monitoring is active and:
- diagnostics newly recover a usable frame
- the caller explicitly forces a refresh
- a resume event occurs while a usable frame is available

**Step 3: Run the frontend helper tests**

Run: `npm.cmd test -- src/utils/monitorRecovery.test.js`

Expected: PASS

### Task 5: Wire automatic recovery into detail and dashboard flows

**Files:**
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/Dashboard.vue`

**Step 1: Use the recovery utility in the detail page**

- Deduplicate recovery calls
- Recover on `visibilitychange`, `focus`, and `pageshow`
- Retry preview on image error
- Reconnect the websocket after unexpected close when still monitoring

**Step 2: Use the recovery utility in the dashboard**

- Route resume events through the existing poller
- Refresh snapshot URLs after recovery

**Step 3: Run frontend tests**

Run: `npm.cmd test`

Expected: PASS

### Task 6: Final verification

**Files:**
- Modify: none expected

**Step 1: Run backend verification**

Run: `pytest -q --basetemp .pytest_tmp`

Expected: PASS

**Step 2: Run frontend verification**

Run: `npm.cmd test`

Expected: PASS

**Step 3: Run frontend build**

Run: `npm.cmd run build`

Expected: PASS
