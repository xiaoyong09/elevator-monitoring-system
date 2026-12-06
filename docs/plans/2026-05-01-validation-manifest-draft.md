# Validation Manifest Draft Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Generate review-ready validation manifest drafts from saved alarm evidence packages.

**Architecture:** Add a standalone script that reads SQLite alarm rows, copies alarm images into a validation directory, and writes a draft manifest. Update the validation summary script to exclude review-pending samples from metrics.

**Tech Stack:** Python, SQLite, pytest, JSON, pathlib/shutil

---

### Task 1: Skip Review-Pending Samples In Summary

**Files:**
- Modify: `scripts/validation_summary.py`
- Modify: `tests/backend/test_validation_summary.py`

**Step 1: Write failing test**

Add a sample with `needs_review: true`, `expected: null`, and `predicted: true`; assert it is not counted in metrics and appears in `skipped_samples`.

**Step 2: Run targeted test**

```powershell
pytest tests/backend/test_validation_summary.py -q --basetemp .pytest_tmp_manifest
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Skip samples where `needs_review` is true or expected/predicted are not booleans. Return `skipped_samples`.

**Step 4: Run targeted test again**

Expected: PASS.

### Task 2: Build Draft Manifest From Alarm Evidence

**Files:**
- Create: `scripts/build_validation_manifest.py`
- Create: `tests/backend/test_build_validation_manifest.py`

**Step 1: Write failing test**

Create a temporary SQLite alarm database with one alarm containing a primary image and evidence frames. Assert the builder writes `manifest.draft.json` and copies evidence files.

**Step 2: Run targeted test**

```powershell
pytest tests/backend/test_build_validation_manifest.py -q --basetemp .pytest_tmp_manifest
```

Expected: FAIL before implementation.

**Step 3: Implement minimal code**

Read alarms from SQLite, parse JSON fields, copy files, write manifest with review-pending samples.

**Step 4: Run targeted test again**

Expected: PASS.

### Task 3: Regression Verification

**Step 1: Run script tests**

```powershell
pytest tests/backend/test_validation_summary.py tests/backend/test_build_validation_manifest.py -q --basetemp .pytest_tmp_manifest
```

Expected: PASS.

**Step 2: Run backend suite**

```powershell
pytest tests/backend -q --basetemp .pytest_tmp_manifest
```

Expected: PASS.

**Step 3: Run frontend build**

```powershell
cd frontend
npm.cmd run build
```

Expected: PASS.
