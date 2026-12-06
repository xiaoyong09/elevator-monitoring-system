# Alarm Snapshot Evidence Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Automatically capture one snapshot when a trap or door-block alarm is created, store the image on disk, link it to the alarm record, and expose it in the alarm query UI.

**Architecture:** Keep alarm records in SQLite and store image evidence as files under a predictable local directory tree. Extend the backend alarm creation flow to capture one current frame without blocking alarm persistence on failure, then add a dedicated image-serving endpoint and minimal frontend UI for preview and download.

**Tech Stack:** Python 3.12, FastAPI, SQLite, OpenCV, Vue 3, Pinia, Element Plus

---

### Task 1: Add backend failing tests for alarm snapshot capture

**Files:**
- Modify: `tests/backend/test_delivery_smoke_flow.py`
- Create: `tests/backend/test_alarm_snapshot_api.py`

**Step 1: Write the failing test**

Add a test that proves a created alarm should include one image path when the monitor has a latest frame.

Example shape:

```python
def test_trap_alarm_persists_snapshot_path(...):
    ...
    assert alarm_payload["images"]
```

Also add a failure-path test proving alarm creation still succeeds when no frame is available and capture metadata records the failure.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: FAIL because no snapshot capture logic exists yet.

**Step 3: Write minimal implementation**

Do not implement everything yet. First add the smallest capture helper or hook point needed to satisfy the tests.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 2: Add alarm evidence file persistence helper

**Files:**
- Modify: `backend/services/elevator_service.py`
- Optionally create: `backend/services/alarm_snapshot_service.py`
- Modify: `backend/models/alarm.py`
- Modify: `tests/backend/test_alarm_snapshot_api.py`

**Step 1: Write the failing test**

Add a focused test for:

- relative image path generation
- date/elevator-based directory structure
- non-blocking failure metadata in `extra_data`

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: FAIL until the helper exists.

**Step 3: Write minimal implementation**

Add a helper that:

- takes elevator id, alarm id, alarm type, and frame
- saves one JPG
- returns a relative path on success
- returns structured failure metadata on failure

Keep the helper deterministic and isolated.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 3: Integrate snapshot capture into trap and door-block alarm creation

**Files:**
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `tests/backend/test_alarm_snapshot_api.py`

**Step 1: Write the failing test**

Add tests that prove:

- trap alarm capture occurs during `_handle_alarm`
- door-block alarm capture occurs during `_handle_door_block`
- alarm creation is not cancelled when snapshot capture fails

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: FAIL until the event handlers enrich alarms with evidence.

**Step 3: Write minimal implementation**

Update the alarm creation flow so that:

- current frame is read from the monitor
- image path is added to `Alarm.images`
- failure metadata is written to `Alarm.extra_data`

Preserve existing alarm emission behavior.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: PASS

Then run: `pytest tests/backend/test_delivery_smoke_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 4: Add an alarm image serving endpoint

**Files:**
- Modify: `backend/api/alarms.py`
- Modify: `tests/backend/test_alarm_snapshot_api.py`

**Step 1: Write the failing test**

Add tests for:

- serving the first alarm image successfully
- 404 when the alarm does not exist
- 404 when the image index is missing
- 404 when the file path points to a missing file

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: FAIL until the endpoint exists.

**Step 3: Write minimal implementation**

Add:

- `GET /api/alarms/{alarm_id}/images/{index}`

Return the linked file as an image response.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 5: Extend alarm API payloads to expose image and capture metadata

**Files:**
- Modify: `backend/api/alarms.py`
- Modify: `tests/backend/test_alarm_snapshot_api.py`
- Modify: `frontend/src/stores/alarm.js`

**Step 1: Write the failing test**

Add a backend test that expects:

- `images`
- `extra_data`

to appear in alarm API responses.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: FAIL because the response schema does not include those fields yet.

**Step 3: Write minimal implementation**

Expose image paths and capture metadata in:

- alarm list
- alarm detail

Keep the schema explicit.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_alarm_snapshot_api.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 6: Add frontend alarm evidence viewing and download flow

**Files:**
- Modify: `frontend/src/views/AlarmList.vue`
- Modify: `frontend/src/stores/alarm.js`
- Optionally create: `frontend/src/utils/alarmEvidence.js`
- Create or modify tests: `frontend/tests/alarmStore.test.js`

**Step 1: Write the failing test**

Add a frontend test or store-level test proving the UI/store can derive:

- evidence available
- evidence missing with capture failure

Also add request-shape coverage if a helper is introduced.

**Step 2: Run test to verify it fails**

Run: `npm test -- alarmStore.test.js`
Expected: FAIL until the evidence handling logic exists.

**Step 3: Write minimal implementation**

Update the alarm list and detail dialog so that:

- list rows show `查看截图` or `截图失败`
- detail dialog shows preview and `下载截图`
- failure reasons from `extra_data.snapshot_capture` are rendered clearly

**Step 4: Run test to verify it passes**

Run: `npm test -- alarmStore.test.js`
Expected: PASS

Then run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 7: Update user-facing docs and operator guidance

**Files:**
- Modify: `docs/现场联调调试操作说明书.md`
- Modify: `docs/alarm-validation-template.md`
- Optionally modify: `tests/frontend/manual_api_alignment.md`

**Step 1: Write the failing check**

List the documentation updates that must exist:

- alarms now preserve one snapshot when available
- alarm list/detail can view/download screenshot evidence
- capture failure is recorded, not silent

Treat missing coverage as the failing condition.

**Step 2: Run check to verify it fails**

Review the current docs manually.
Expected: They do not yet describe alarm-linked snapshots.

**Step 3: Write minimal implementation**

Update the relevant docs and checklists.

**Step 4: Run check to verify it passes**

Review the updated docs and confirm the new evidence flow is covered.

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 8: Run end-to-end verification and record blockers

**Files:**
- Review: backend tests
- Review: frontend tests

**Step 1: Run backend verification**

Run: `pytest -q`
Expected: PASS

**Step 2: Run frontend verification**

Run: `npm test`
Expected: PASS

**Step 3: Run frontend build**

Run: `npm run build`
Expected: PASS

**Step 4: Summarize actual evidence**

Report:

- whether alarm image files are created
- whether image API works
- whether the UI shows preview/download and failure reasons
- any remaining blocker such as lack of real RTSP frames in the current environment
