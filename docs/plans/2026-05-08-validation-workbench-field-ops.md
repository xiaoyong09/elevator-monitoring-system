# Validation Workbench Field Ops Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add bundled evidence files, table filtering with bulk review, and current-operator reviewer autofill to the validation workbench.

**Architecture:** Extend the validation export service to copy available evidence files into the package, add frontend helpers for filtering and bulk audit actions, and introduce a local operator profile reused by Settings and the validation page.

**Tech Stack:** FastAPI, pytest, Python stdlib `pathlib` and `zipfile`, Vue 3, Pinia, Element Plus, Vitest, Vite.

---

### Task 1: Acceptance Package Evidence Bundling

**Files:**
- Modify: `tests/backend/test_validation_workbench_api.py`
- Modify: `backend/services/validation_workbench_service.py`

**Step 1: Write the failing tests**

Add tests that assert:

- `export_acceptance_package("default")` includes copied files under `evidence/` when referenced files exist.
- Missing evidence references do not raise.
- Evidence index JSON records whether each file was packaged or missing.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_validation_workbench_api.py::test_validation_service_exports_acceptance_package_with_evidence_files -q --basetemp .pytest_tmp_validation_field_ops_backend_red`

Expected: FAIL because the ZIP currently contains metadata only.

**Step 3: Write minimal implementation**

In `ValidationWorkbenchService`:

- Add runtime-root aware path resolution for evidence references.
- Collect evidence file metadata from samples.
- Copy unique existing files into the ZIP under `evidence/`.
- Include packaged and missing-file metadata in the evidence index payload.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_field_ops_backend`

Expected: PASS.

### Task 2: Filtering And Bulk Review Helpers

**Files:**
- Modify: `frontend/src/utils/validationWorkbench.test.js`
- Modify: `frontend/src/utils/validationWorkbench.js`

**Step 1: Write the failing tests**

Add tests for:

- Filtering by review status, alarm type, and keyword.
- Bulk review audit that updates selected rows and stamps reviewer/time consistently.

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run src/utils/validationWorkbench.test.js`

Expected: FAIL because the helpers do not exist.

**Step 3: Write minimal implementation**

In `validationWorkbench.js`:

- Add filter normalization and row matching helpers.
- Add `filterValidationSamples`.
- Add `applyBulkReviewAudit`.

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run src/utils/validationWorkbench.test.js`

Expected: PASS.

### Task 3: Current Operator Profile Helpers

**Files:**
- Create: `frontend/src/utils/operatorSession.js`
- Create: `frontend/src/utils/operatorSession.test.js`

**Step 1: Write the failing tests**

Add tests that assert:

- Reading from empty storage returns a blank operator profile.
- Saving and reading an operator name round-trips.
- Clearing the operator profile removes it.

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run src/utils/operatorSession.test.js`

Expected: FAIL because the helper file does not exist.

**Step 3: Write minimal implementation**

Create localStorage-backed helpers for:

- `getCurrentOperatorName`
- `setCurrentOperatorName`

Keep them browser-safe for tests and SSR-like environments.

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run src/utils/operatorSession.test.js`

Expected: PASS.

### Task 4: Settings And Workbench Integration

**Files:**
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/views\ValidationWorkbench.vue`

**Step 1: Integrate current operator in Settings**

- Add a `当前操作人` input in Settings.
- Load it from local storage on mount.
- Save it together with the operator token flow.
- Reset restores the saved local operator rather than discarding it silently.

**Step 2: Integrate reviewer autofill**

- Load current operator in the validation workbench.
- If `manifest.reviewer` is blank after manifest load, prefill it.
- Reuse it for single-row and bulk review audit actions.

**Step 3: Add filter and bulk-review UI**

- Add review status, alarm type, and keyword filters above the table.
- Add a selection column and selected-count indicator.
- Add bulk confirm, bulk exclude, bulk pending, and clear-selection actions.
- Bind the table to filtered samples rather than the full array.

**Step 4: Run frontend tests and build**

Run:

- `npm.cmd test -- --run src/utils/validationWorkbench.test.js src/utils/operatorSession.test.js`
- `npm.cmd run build`

Expected: PASS.

### Task 5: Full Verification

**Files:**
- No code changes expected.

**Step 1: Backend full**

Run: `pytest tests/backend -q --basetemp .pytest_tmp_validation_field_ops_full`

Expected: PASS.

**Step 2: Frontend full**

Run:

- `npm.cmd test -- --run`
- `npm.cmd run build`

Expected: PASS.

**Step 3: Browser smoke**

Open `/settings` and `/validation` and verify:

- Current operator can be entered and persists.
- Validation reviewer autofills from that operator.
- Filters narrow the sample list.
- Bulk review changes selected samples only.
- Acceptance package export controls still render cleanly.
