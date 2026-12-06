# Validation Workbench Review Status Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add sample review status so only confirmed validation samples enter recognition metrics.

**Architecture:** Extend the existing JSON manifest shape with `review_status`, normalize it in the validation workbench service, and update the summary script to skip pending/excluded samples. The Vue workbench adds a compact status selector and review count summary without changing storage or adding new database tables.

**Tech Stack:** Python, pytest, FastAPI service tests, Vue 3, Element Plus, Vitest, Vite.

---

### Task 1: Summary Review Status Semantics

**Files:**
- Modify: `tests/backend/test_validation_summary.py`
- Modify: `scripts/validation_summary.py`

**Step 1: Write the failing test**

Add `test_summarize_manifest_uses_only_confirmed_review_samples`:

- Build a manifest with one confirmed true positive, one pending true positive, and one excluded false positive.
- Assert `summary["overall"]["total_samples"] == 1`.
- Assert `summary["overall"]["true_positives"] == 1`.
- Assert `summary["review_counts"] == {"confirmed": 1, "pending": 1, "excluded": 1}`.
- Assert skipped samples contain `review_pending` and `review_excluded`.

**Step 2: Run red test**

Run: `pytest tests/backend/test_validation_summary.py::test_summarize_manifest_uses_only_confirmed_review_samples -q --basetemp .pytest_tmp_validation_review_status_red`

Expected: FAIL because `review_counts` and review-status skips do not exist.

**Step 3: Implement minimal summary support**

In `scripts/validation_summary.py`:

- Add `KNOWN_REVIEW_STATUSES = {"pending", "confirmed", "excluded"}`.
- Add `_review_status(sample)` that returns `confirmed` when missing, returns the known value when valid, and returns `pending` when unknown.
- Count review statuses in `summarize_manifest`.
- Update `_skip_reason` to return `review_pending` and `review_excluded`.
- Return `review_counts` in the summary payload.

**Step 4: Run summary tests**

Run: `pytest tests/backend/test_validation_summary.py -q --basetemp .pytest_tmp_validation_review_status_summary`

Expected: PASS.

### Task 2: Service Normalization And Markdown Report

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/services/validation_workbench_service.py`

**Step 1: Write failing tests**

Update/add tests to assert:

- `append_alarm_sample` creates `review_status == "pending"` and the returned summary has `overall.total_samples == 0`.
- Saving a sample with `review_status == "excluded"` preserves the field.
- `export_markdown_report` includes `Review Status`, `Pending Review`, and the sample status value.

**Step 2: Run red tests**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_service_appends_alarm_sample -q --basetemp .pytest_tmp_validation_review_status_service_red`

Expected: FAIL because alarm-derived samples are currently counted and have no review status.

**Step 3: Implement minimal service support**

In `ValidationWorkbenchService`:

- Preserve `review_status` in `_normalize_sample`.
- Normalize missing status to `confirmed`.
- Normalize unknown status to `pending`.
- Set `_sample_from_alarm(...)"review_status"` to `pending`.
- Add review counts and review status to Markdown output.

**Step 4: Run workbench backend tests**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_review_status_service`

Expected: PASS.

### Task 3: Frontend Helper Semantics

**Files:**
- Modify: `frontend/src/utils/validationWorkbench.test.js`
- Modify: `frontend/src/utils/validationWorkbench.js`

**Step 1: Write failing tests**

Add tests for:

- `createBlankValidationSample()` returns `review_status: "confirmed"`.
- `normalizeValidationSample({ review_status: "pending" })` preserves `pending`.
- `normalizeValidationSample({ review_status: "bad" })` returns `pending`.
- `getReviewCounts({ review_counts: { pending: 2 } })` returns zero-filled counts.

**Step 2: Run red tests**

Run: `npm.cmd test -- validationWorkbench.test.js`

Expected: FAIL because helper semantics are missing.

**Step 3: Implement minimal helper support**

In `validationWorkbench.js`:

- Add `normalizeReviewStatus`.
- Add `getReviewCounts`.
- Include `review_status` in sample normalization.

**Step 4: Run helper tests**

Run: `npm.cmd test -- validationWorkbench.test.js`

Expected: PASS.

### Task 4: Frontend Workbench UI

**Files:**
- Modify: `frontend/src/views/ValidationWorkbench.vue`

**Step 1: Update summary grid**

- Import `getReviewCounts`.
- Add `reviewCounts` computed.
- Change `总样本` label to `有效样本`.
- Add `待复核`, `已确认`, and `已排除` summary cards.

**Step 2: Add table status selector**

- Add an `el-table-column` labeled `复核状态`.
- Use `el-select` with `pending`, `confirmed`, and `excluded`.
- Keep width stable around 130px.

**Step 3: Run frontend tests and build**

Run:

- `npm.cmd test`
- `npm.cmd run build`

Expected: both PASS.

### Task 5: Full Verification

**Files:**
- No code changes expected.

**Step 1: Backend target**

Run: `pytest tests/backend/test_validation_summary.py tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_review_status_target`

Expected: PASS.

**Step 2: Backend full**

Run: `pytest tests/backend -q --basetemp .pytest_tmp_validation_review_status_full`

Expected: PASS.

**Step 3: Frontend full**

Run:

- `npm.cmd test`
- `npm.cmd run build`

Expected: PASS.

**Step 4: Browser smoke**

Open `/validation`, verify:

- Summary cards show review counts.
- Table has `复核状态`.
- No browser console warnings or errors.
