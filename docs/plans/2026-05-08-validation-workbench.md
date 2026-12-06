# Validation Workbench Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a web validation workbench for editing alarm validation manifests, computing summary metrics, and exporting JSON evidence packages.

**Architecture:** Keep validation data as JSON files under `data/validation` for MVP. Add a small backend service plus FastAPI router that reuses `scripts.validation_summary.summarize_manifest`; add a Vue route and local-state page for editing samples and viewing metrics.

**Tech Stack:** FastAPI, pytest, JSON files, Vue 3, Vue Router, Element Plus, Vite, Vitest

---

## Notes

- This workspace is not a git repository, so "Commit" steps are optional checkpoints for a future versioned workspace.
- Use TDD for each behavior: write the test, verify it fails, implement, verify it passes.
- Do not add video upload or automatic detection replay in this MVP.

### Task 1: Backend Validation Service

**Files:**
- Create: `backend/services/validation_workbench_service.py`
- Test: `tests/backend/test_validation_workbench_api.py`

**Step 1: Write the failing test**

Add tests for:

```python
def test_validation_service_creates_default_manifest(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    result = service.get_manifest("default")
    assert result["manifest"]["site_name"] == ""
    assert result["summary"]["overall"]["total_samples"] == 0
```

```python
def test_validation_service_rejects_unsafe_manifest_name(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    with pytest.raises(ValueError):
        service.get_manifest("../bad")
```

**Step 2: Run test to verify it fails**

Run:

```powershell
pytest tests/backend/test_validation_workbench_api.py::test_validation_service_creates_default_manifest tests/backend/test_validation_workbench_api.py::test_validation_service_rejects_unsafe_manifest_name -q --basetemp .pytest_tmp_validation_workbench
```

Expected: FAIL because `ValidationWorkbenchService` does not exist.

**Step 3: Implement minimal code**

Create the service with:

- `__init__(validation_root: Path)`
- `resolve_manifest_path(manifest_name: str) -> Path`
- `get_manifest(manifest_name: str) -> dict`
- default manifest shape:

```python
{
    "site_name": "",
    "captured_at": "",
    "notes": "",
    "samples": [],
}
```

Return:

```python
{
    "manifest_name": manifest_name,
    "manifest": manifest,
    "summary": summarize_manifest(manifest, manifest_path=path),
}
```

**Step 4: Run test to verify it passes**

Run the same targeted pytest command.

Expected: PASS.

**Step 5: Optional commit**

```bash
git add backend/services/validation_workbench_service.py tests/backend/test_validation_workbench_api.py
git commit -m "feat: add validation workbench service"
```

### Task 2: Backend Validation API

**Files:**
- Create: `backend/api/validation.py`
- Modify: `backend/main.py`
- Test: `tests/backend/test_validation_workbench_api.py`

**Step 1: Write the failing test**

Add tests that:

- `GET /api/validation/manifests/default` returns default manifest and summary.
- `PUT /api/validation/manifests/default` persists sample rows.
- `GET /api/validation/manifests/default/export` returns manifest and summary.
- unsafe names return `400`.

**Step 2: Run test to verify it fails**

Run:

```powershell
pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_workbench
```

Expected: FAIL because the router is not registered.

**Step 3: Implement minimal code**

Add `backend/api/validation.py` with routes:

- `GET /api/validation/manifests`
- `GET /api/validation/manifests/{manifest_name}`
- `PUT /api/validation/manifests/{manifest_name}`
- `POST /api/validation/manifests/{manifest_name}/summary`
- `GET /api/validation/manifests/{manifest_name}/export`

Register the router in `backend/main.py`.

Use existing `require_write_access` on the `PUT` route.

**Step 4: Run test to verify it passes**

Run the same backend test file.

Expected: PASS.

**Step 5: Optional commit**

```bash
git add backend/api/validation.py backend/main.py tests/backend/test_validation_workbench_api.py
git commit -m "feat: expose validation workbench api"
```

### Task 3: Frontend Validation Helpers

**Files:**
- Create: `frontend/src/utils/validationWorkbench.js`
- Test: `frontend/src/utils/validationWorkbench.test.js`

**Step 1: Write the failing test**

Add tests for:

```javascript
it('builds a blank validation sample with a stable id prefix', () => {
  const sample = createBlankValidationSample(3)
  expect(sample.sample_id).toBe('sample-003')
  expect(sample.alarm_type).toBe('trap')
})
```

```javascript
it('formats null rates as pending sample text', () => {
  expect(formatValidationRate(null)).toBe('样本不足')
})
```

**Step 2: Run test to verify it fails**

Run:

```powershell
npm.cmd test -- validationWorkbench.test.js
```

Expected: FAIL because the helper module does not exist.

**Step 3: Implement minimal code**

Create helpers:

- `createBlankValidationSample(index)`
- `normalizeValidationManifest(payload)`
- `formatValidationRate(value)`
- `getValidationWarning(summary)`

**Step 4: Run test to verify it passes**

Run the same targeted frontend test command.

Expected: PASS.

**Step 5: Optional commit**

```bash
git add frontend/src/utils/validationWorkbench.js frontend/src/utils/validationWorkbench.test.js
git commit -m "feat: add validation workbench frontend helpers"
```

### Task 4: Frontend Workbench Page And Route

**Files:**
- Create: `frontend/src/views/ValidationWorkbench.vue`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/App.vue`
- Verify: `frontend/package.json`

**Step 1: Write the failing verification**

Add or extend a lightweight frontend test that imports the router and checks a `/validation` route exists, or rely on build failure before route/page creation if import paths are missing.

**Step 2: Run verification to see it fail**

Run:

```powershell
npm.cmd run build
```

Expected: FAIL if the route references a missing page, or the route test fails if added.

**Step 3: Implement minimal page**

Build `ValidationWorkbench.vue` with:

- Metadata form.
- Editable `el-table` sample rows.
- Add/remove row actions.
- Save and refresh summary actions.
- Summary metric cards.
- Export JSON action using browser download.

Add navigation entry in `App.vue`.

**Step 4: Run verification**

Run:

```powershell
npm.cmd test
npm.cmd run build
```

Expected: PASS.

**Step 5: Optional commit**

```bash
git add frontend/src/views/ValidationWorkbench.vue frontend/src/router/index.js frontend/src/App.vue
git commit -m "feat: add validation workbench page"
```

### Task 5: Full Regression

**Files:**
- No new production files beyond prior tasks.

**Step 1: Run backend regression**

```powershell
pytest tests/backend -q --basetemp .pytest_tmp_validation_workbench
```

Expected: PASS.

**Step 2: Run frontend tests**

```powershell
cd frontend
npm.cmd test
```

Expected: PASS.

**Step 3: Run frontend build**

```powershell
cd frontend
npm.cmd run build
```

Expected: PASS.

**Step 4: Report residual risks**

Mention:

- Recognition metrics still depend on real, labeled field samples.
- The MVP stores JSON files rather than adding database-backed workflows.
- Video replay and automatic detection validation remain future work.
