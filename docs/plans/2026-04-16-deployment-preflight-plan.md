# Deployment Preflight Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a deployment preflight flow that catches common field blockers before smoke execution or live RTSP debugging begins.

**Architecture:** Introduce a backend readiness builder and API endpoint, then reuse that endpoint from the pilot smoke runner and a small Windows preflight entrypoint so the field team gets one consistent source of truth.

**Tech Stack:** Python, FastAPI, pytest, Windows batch scripts

---

### Task 1: Add failing backend deployment readiness tests

**Files:**
- Create: `tests/backend/test_deployment_readiness_api.py`

**Step 1: Write the failing tests**

- Add one test that expects `overall_status == "fail"` when the frontend build is
  missing and write protection is enabled without an operator token.
- Add one test that expects warning counts and elevator risk summaries for
  incomplete elevator records.

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_deployment_readiness_api.py -q --basetemp .pytest_tmp`

Expected: FAIL because the readiness endpoint does not exist yet.

### Task 2: Add failing smoke runner tests

**Files:**
- Modify: `tests/backend/test_pilot_smoke_runner.py`

**Step 1: Write the failing tests**

- Assert the runner raises `SmokeError` on blocking readiness.
- Assert warning-only readiness is recorded without aborting the run.
- Add a help test for the new deployment preflight script if created.

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_pilot_smoke_runner.py -q --basetemp .pytest_tmp`

Expected: FAIL because the runner does not yet evaluate deployment readiness.

### Task 3: Implement backend deployment readiness summary

**Files:**
- Create: `backend/services/deployment_readiness.py`
- Modify: `backend/main.py`

**Step 1: Add a readiness builder**

Compute structured checks for frontend build, operator token, voice runtime,
WeChat configuration, field docs, and elevator inventory risks.

**Step 2: Add the API route**

Expose `GET /api/system/deployment-readiness` and keep the response
non-destructive and easy for scripts to consume.

**Step 3: Run backend tests**

Run: `pytest tests/backend/test_deployment_readiness_api.py -q --basetemp .pytest_tmp`

Expected: PASS

### Task 4: Gate smoke and add Windows preflight entrypoint

**Files:**
- Modify: `scripts/pilot_smoke.py`
- Create: `scripts/deployment_preflight.py`
- Create: `deploy/windows/run_preflight_check.bat`

**Step 1: Add readiness gating to smoke**

Call the readiness endpoint before any smoke mutation and stop early on
blocking items.

**Step 2: Add the standalone preflight script**

Print a concise summary, save a JSON report, and exit non-zero on blocking
items.

**Step 3: Run smoke runner tests**

Run: `pytest tests/backend/test_pilot_smoke_runner.py -q --basetemp .pytest_tmp`

Expected: PASS

### Task 5: Update docs and verify the full flow

**Files:**
- Modify: `部署测试指南.md`
- Modify: `docs/rtsp-field-runbook.md`
- Modify: `tests/backend/test_acceptance_docs.py`

**Step 1: Document the new preflight order**

Tell operators to run preflight before smoke, then live RTSP checks.

**Step 2: Add delivery asset assertions**

Verify the new batch entrypoint exists.

**Step 3: Run final verification**

Run: `pytest -q --basetemp .pytest_tmp`
Run: `npm.cmd test`
Run: `npm.cmd run build`

Expected: PASS
