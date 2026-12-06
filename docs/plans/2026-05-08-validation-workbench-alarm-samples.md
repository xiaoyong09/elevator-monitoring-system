# Validation Workbench Alarm Samples Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Let operators add validation samples from real alarm records and export a Markdown validation report.

**Architecture:** Keep validation manifests as JSON files under the existing validation root. Add backend service methods and API endpoints for alarm-derived samples and Markdown report rendering, then expose them in the existing Vue workbench using the current API client and Element Plus controls.

**Tech Stack:** FastAPI, pytest, Vue 3, Element Plus, Vitest, Vite.

---

### Task 1: Backend Service Alarm Sample Drafting

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/services/validation_workbench_service.py`

**Step 1: Write the failing test**

Add a test that constructs a `backend.models.alarm.Alarm`, calls `ValidationWorkbenchService.append_alarm_sample("default", alarm)`, and asserts:

- Returned manifest has one sample.
- Sample id starts with `alarm-<alarm.id>`.
- `alarm_type`, `source`, `expected`, and `predicted` are mapped from the alarm.
- `alarm_id`, `elevator_id`, `elevator_name`, and `occurred_at` are preserved.
- Summary total samples is `1`.

Also add a duplicate-id test that appends the same alarm twice and expects unique sample ids.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_service_appends_alarm_sample -q --basetemp .pytest_tmp_validation_workbench_phase2_red`

Expected: FAIL because `append_alarm_sample` does not exist.

**Step 3: Write minimal implementation**

In `ValidationWorkbenchService`:

- Add `append_alarm_sample(self, manifest_name, alarm)`.
- Add `_sample_from_alarm(self, alarm, existing_samples)`.
- Add `_unique_sample_id(self, base_id, existing_samples)`.
- Update `_normalize_sample` to preserve optional provenance fields.

**Step 4: Run target tests**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_workbench_phase2_task1`

Expected: PASS.

**Step 5: Version-control note**

This workspace is not a git repository, so no commit step is available.

### Task 2: Backend API Routes

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/api/validation.py`

**Step 1: Write the failing tests**

Add tests for:

- `POST /api/validation/manifests/default/samples/from-alarm/alarm-1` appends a sample from the injected alarm service.
- The same route returns `404` when the alarm service returns no alarm.
- The route requires the operator token when auth is enabled.

Use a small fake alarm service with `get_alarm(alarm_id)`.

**Step 2: Run red tests**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_api_appends_sample_from_alarm -q --basetemp .pytest_tmp_validation_workbench_phase2_api_red`

Expected: FAIL with `404` because the route does not exist.

**Step 3: Write minimal implementation**

In `backend/api/validation.py`:

- Import `get_alarm_service` from `backend.api.alarms`.
- Add `_require_alarm_service`.
- Add POST route with `require_write_access`.
- Return `404` for unknown alarm id.
- Convert `ValueError` to `400`.

**Step 4: Run target tests**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_workbench_phase2_task2`

Expected: PASS.

**Step 5: Version-control note**

This workspace is not a git repository, so no commit step is available.

### Task 3: Markdown Report Export

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/services/validation_workbench_service.py`
- Modify: `backend/api/validation.py`

**Step 1: Write the failing tests**

Add tests that:

- Call `service.export_markdown_report("default")` after saving a manifest and assert it contains title, sample id, and summary labels.
- Call `GET /api/validation/manifests/default/report.md` and assert status `200`, content type contains `text/markdown`, and body contains the sample id.

**Step 2: Run red tests**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_api_exports_markdown_report -q --basetemp .pytest_tmp_validation_workbench_phase2_md_red`

Expected: FAIL because the route does not exist.

**Step 3: Write minimal implementation**

In `ValidationWorkbenchService`:

- Add `export_markdown_report(self, manifest_name) -> str`.
- Escape Markdown table cell separators.
- Include manifest metadata, summary metrics, warning, and sample rows.

In `backend/api/validation.py`:

- Add `GET /manifests/{manifest_name:path}/report.md`.
- Return `fastapi.responses.Response` with media type `text/markdown; charset=utf-8`.
- Set a content-disposition attachment filename.

**Step 4: Run target tests**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_workbench_phase2_task3`

Expected: PASS.

**Step 5: Version-control note**

This workspace is not a git repository, so no commit step is available.

### Task 4: Frontend Helper Tests

**Files:**
- Modify: `frontend/src/utils/validationWorkbench.test.js`
- Modify: `frontend/src/utils/validationWorkbench.js`

**Step 1: Write the failing tests**

Add tests for:

- `normalizeValidationSample` preserving `alarm_id`, `elevator_id`, `elevator_name`, and `occurred_at`.
- `buildValidationReportFilename("default")` returning `default-validation-report.md`.

**Step 2: Run red tests**

Run: `npm.cmd test -- validationWorkbench.test.js`

Expected: FAIL because `buildValidationReportFilename` is missing and provenance is not preserved.

**Step 3: Write minimal implementation**

Update `validationWorkbench.js` to preserve provenance fields and add `buildValidationReportFilename`.

**Step 4: Run target tests**

Run: `npm.cmd test -- validationWorkbench.test.js`

Expected: PASS.

**Step 5: Version-control note**

This workspace is not a git repository, so no commit step is available.

### Task 5: Frontend Workbench Integration

**Files:**
- Modify: `frontend/src/views/ValidationWorkbench.vue`

**Step 1: Implement with existing tested helpers**

Add:

- Recent alarm dialog state.
- `loadRecentAlarms()`.
- `openAlarmDialog()`.
- `addSampleFromAlarm(alarm)`.
- `exportMarkdownReport()`.
- Toolbar buttons for "Add From Alarm" and "Export Markdown".

Use `/alarms?limit=50`, `/validation/manifests/${manifestName}/samples/from-alarm/${alarm.id}`, and `/validation/manifests/${manifestName}/report.md`.

**Step 2: Run frontend tests**

Run: `npm.cmd test`

Expected: PASS.

**Step 3: Run frontend build**

Run: `npm.cmd run build`

Expected: PASS.

**Step 4: Version-control note**

This workspace is not a git repository, so no commit step is available.

### Task 6: Full Verification

**Files:**
- No code changes expected.

**Step 1: Run backend target**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_workbench_phase2_target`

Expected: PASS.

**Step 2: Run backend full suite**

Run: `pytest tests/backend -q --basetemp .pytest_tmp_validation_workbench_phase2`

Expected: PASS.

**Step 3: Run frontend test suite**

Run: `npm.cmd test`

Expected: PASS.

**Step 4: Run frontend build**

Run: `npm.cmd run build`

Expected: PASS.

**Step 5: Manual API smoke if server is running**

Call:

- `GET http://127.0.0.1:8000/api/validation/manifests/default`
- `GET http://127.0.0.1:8000/api/validation/manifests/default/report.md`

Expected: both return `200` when the backend server is available.
