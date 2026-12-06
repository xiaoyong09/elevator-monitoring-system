# Login And Permissions Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a real login flow, session status, and route-level permission guard on top of the existing shared-token write protection.

**Architecture:** Keep the backend stateless and reuse the current `X-Operator-Token` model. Add a small auth API for status/login/logout, then add a frontend auth store, login route, route metadata, and 401 redirect handling so the app can switch cleanly between read-only and writable modes.

**Tech Stack:** FastAPI, Vue 3, Pinia, Vue Router, Axios, Pytest, Vitest.

---

### Task 1: Backend Auth API Red Tests

**Files:**
- Modify: `tests/backend/test_write_auth.py`

**Step 1: Write the failing tests**

Add tests that verify:

- `GET /api/auth/status` reports writable mode when protection is disabled
- `GET /api/auth/status` reports read-only when protection is enabled and no token is provided
- `POST /api/auth/login` accepts the correct shared token
- `POST /api/auth/login` rejects the wrong token

**Step 2: Run test to verify it fails**

Run:

- `pytest tests/backend/test_write_auth.py -q`

Expected: FAIL because the auth API routes do not exist yet.

**Step 3: Write minimal implementation**

- Extend auth helpers with token validation/status helpers.
- Add `backend/api/auth.py`.
- Include the router in `backend/main.py`.

**Step 4: Run test to verify it passes**

Run:

- `pytest tests/backend/test_write_auth.py -q`

Expected: PASS.

### Task 2: Frontend Auth Store And Router Red Tests

**Files:**
- Create: `frontend/tests/authStore.test.js`
- Modify: `frontend/src/router/index.test.js`

**Step 1: Write the failing tests**

Add tests that verify:

- auth store loads server status and reflects read-only vs writable state
- login route exists
- protected routes are marked with auth metadata

**Step 2: Run test to verify it fails**

Run:

- `npm.cmd test -- --run tests/authStore.test.js src/router/index.test.js`

Expected: FAIL because the auth store and login route do not exist.

**Step 3: Write minimal implementation**

- Add `frontend/src/stores/auth.js`
- add route metadata and `/login`

**Step 4: Run test to verify it passes**

Run:

- `npm.cmd test -- --run tests/authStore.test.js src/router/index.test.js`

Expected: PASS.

### Task 3: Login UI And Session Wiring

**Files:**
- Create: `frontend/src/views/Login.vue`
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/App.vue`
- Modify: `frontend/src/main.js` only if registration changes are needed

**Step 1: Add login flow**

- Create a login form with operator name and shared token
- call `/api/auth/login`
- persist token and operator name locally on success
- redirect to the requested protected route or dashboard

**Step 2: Add route guard and 401 recovery**

- guard protected routes when auth is enabled and local token is not valid
- on 401, clear stored token and redirect to `/login`

**Step 3: Surface current mode**

- show read-only / writable state in the app header
- add logout entry when in writable mode

**Step 4: Run targeted verification**

Run:

- `npm.cmd test -- --run tests/authStore.test.js src/router/index.test.js`
- `npm.cmd run build`

Expected: PASS.

### Task 4: Full Verification

**Files:**
- No code changes expected.

**Step 1: Backend**

Run:

- `pytest tests/backend/test_write_auth.py tests/backend/test_app_runtime_context.py tests/backend/test_config_voice_api.py -q`

Expected: PASS.

**Step 2: Frontend**

Run:

- `npm.cmd test -- --run`
- `npm.cmd run build`

Expected: PASS.

**Step 3: Browser smoke**

Verify:

- `/login` renders
- protected pages redirect to login when auth is enabled and the token is missing
- successful login returns to the intended page
- logout returns the app to read-only mode
