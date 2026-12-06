# Validation Workbench Acceptance Package Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add evidence preview, acceptance package export, and reviewer audit fields to the validation workbench.

**Architecture:** Extend the existing JSON manifest with reviewer/evidence fields, add backend evidence-index and ZIP export helpers, and enhance the Vue workbench with preview and review-audit UI using current alarm APIs.

**Tech Stack:** FastAPI, pytest, Python stdlib `zipfile`, Vue 3, Element Plus, Vitest, Vite.

---

### Task 1: Backend Manifest And Evidence Index

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/services/validation_workbench_service.py`

**Step 1: Write failing tests**

Add tests that assert:

- `save_manifest` preserves manifest `reviewer`.
- `_normalize_sample` preserves `reviewer`, `reviewed_at`, and `evidence_images`.
- `append_alarm_sample` copies `alarm.images` to `evidence_images`.
- `export_evidence_index("default")` returns Markdown/JSON-ready data with sample id, alarm id, source, evidence images, reviewer, and reviewed time.

**Step 2: Run red tests**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_service_preserves_reviewer_and_evidence_fields -q --basetemp .pytest_tmp_acceptance_package_backend_red`

Expected: FAIL because the fields and export helper do not exist.

**Step 3: Implement minimal service support**

In `ValidationWorkbenchService`:

- Add `reviewer` to `DEFAULT_MANIFEST`.
- Preserve manifest reviewer in `_normalize_manifest`.
- Preserve sample `reviewer`, `reviewed_at`, and normalized list `evidence_images`.
- Add `evidence_images` in `_sample_from_alarm`.
- Add `export_evidence_index`.
- Add Markdown rendering helper for the evidence index.

**Step 4: Run target tests**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_acceptance_package_backend`

Expected: PASS.

### Task 2: Backend Acceptance Package Route

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/services/validation_workbench_service.py`
- Modify: `backend/api/validation.py`

**Step 1: Write failing tests**

Add tests that:

- Call `service.export_acceptance_package("default")`, open it as a ZIP, and assert it contains report, JSON export, evidence-index Markdown, and evidence-index JSON.
- Call `GET /api/validation/manifests/default/acceptance-package.zip` and assert status `200` and content type contains `application/zip`.

**Step 2: Run red tests**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_api_exports_acceptance_package_zip -q --basetemp .pytest_tmp_acceptance_package_zip_red`

Expected: FAIL because the route does not exist.

**Step 3: Implement minimal ZIP export**

In service:

- Add `export_acceptance_package(manifest_name) -> bytes`.
- Use `zipfile.ZipFile` and `io.BytesIO`.
- Write four files with stable names.

In API:

- Add `GET /manifests/{manifest_name}/acceptance-package.zip`.
- Return `Response(..., media_type="application/zip")` with attachment filename.

**Step 4: Run backend target tests**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_acceptance_package_zip`

Expected: PASS.

### Task 3: Frontend Helper Tests

**Files:**
- Modify: `frontend/src/utils/validationWorkbench.test.js`
- Modify: `frontend/src/utils/validationWorkbench.js`

**Step 1: Write failing tests**

Add tests for:

- `buildValidationPackageFilename("default")`.
- `buildAlarmImagePath("alarm/1", 0)` encoding the alarm id.
- `applyReviewAudit(sample, "confirmed", "operator", "2026-05-08T10:00:00.000Z")`.
- Normalization preserving reviewer, reviewed_at, and evidence_images.

**Step 2: Run red tests**

Run: `npm.cmd test -- validationWorkbench.test.js`

Expected: FAIL because the helpers are missing.

**Step 3: Implement helper support**

In `validationWorkbench.js`:

- Add `buildValidationPackageFilename`.
- Add `buildAlarmImagePath`.
- Add `applyReviewAudit`.
- Preserve evidence and reviewer fields in sample/manifest normalization.

**Step 4: Run helper tests**

Run: `npm.cmd test -- validationWorkbench.test.js`

Expected: PASS.

### Task 4: Frontend Workbench Integration

**Files:**
- Modify: `frontend/src/views/ValidationWorkbench.vue`

**Step 1: Add reviewer input and audit columns**

- Add `复核人` input to the manifest form.
- Add sample columns `复核人` and `复核时间`.
- Change review status select to call `updateSampleReviewStatus(row, status)`.

**Step 2: Add evidence preview**

- Import `buildAlarmImagePath` and `buildApiUrl`.
- Add preview button in row actions.
- Add dialog that shows sample source, notes, alarm detail, and image thumbnails.
- Load alarm detail from `/alarms/{alarm_id}` when present.

**Step 3: Add acceptance package button**

- Add header button `导出验收包`.
- Call `/validation/manifests/${manifestName}/acceptance-package.zip` as blob.
- Download with `buildValidationPackageFilename`.

**Step 4: Run frontend tests and build**

Run:

- `npm.cmd test`
- `npm.cmd run build`

Expected: PASS.

### Task 5: Full Verification

**Files:**
- No code changes expected.

**Step 1: Backend full**

Run: `pytest tests/backend -q --basetemp .pytest_tmp_acceptance_package_full`

Expected: PASS.

**Step 2: Frontend full**

Run:

- `npm.cmd test`
- `npm.cmd run build`

Expected: PASS.

**Step 3: Browser smoke**

Open `/validation` and verify:

- `导出验收包` button is visible.
- `复核人`, `复核时间`, and evidence preview controls are visible.
- Evidence preview dialog opens for a sample.
- No console warnings or errors.
