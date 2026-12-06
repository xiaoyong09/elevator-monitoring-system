# WeChat Startup Guidance Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add first-run and ongoing guidance for WeChat Official Account notification setup, including configuration status, missing-field explanation, and test-message verification.

**Architecture:** Keep WeChat credentials stored in local system configuration and add explicit status/validation endpoints rather than making the frontend infer readiness. Surface the flow in two places: a homepage reminder and a guided WeChat settings tab with validation feedback and a test-message action.

**Tech Stack:** Python 3.12, FastAPI, Vue 3, Pinia, Element Plus

---

### Task 1: Add failing backend tests for WeChat configuration status

**Files:**
- Create: `tests/backend/test_wechat_guidance.py`

**Step 1: Write the failing test**

Add tests that expect:

- incomplete config returns `configured = false`
- missing field names are listed
- validation status defaults to `never`

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_wechat_guidance.py -q`
Expected: FAIL because the status endpoint does not exist yet.

**Step 3: Write minimal implementation**

Add the smallest status endpoint and config helper needed.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_wechat_guidance.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 2: Add failing backend tests for test-message behavior

**Files:**
- Modify: `tests/backend/test_wechat_guidance.py`
- Modify: `backend/services/wechat_push_service.py`

**Step 1: Write the failing test**

Add tests for:

- no assignee `openid`
- mocked success
- mocked failure

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_wechat_guidance.py -q`
Expected: FAIL until the endpoint and validation recording exist.

**Step 3: Write minimal implementation**

Add:

- backend test-message endpoint
- validation result persistence fields in config
- wiring to the push service

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_wechat_guidance.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 3: Expose WeChat status in frontend settings and add helper tests

**Files:**
- Create or modify: `frontend/tests/wechatStatus.test.js`
- Create or modify: `frontend/src/utils/wechatStatus.js`
- Modify: `frontend/src/views/Settings.vue`

**Step 1: Write the failing test**

Add helper tests that prove the frontend can interpret:

- unconfigured
- configured but unvalidated
- configured and validated
- configured but blocked by missing `openid`

**Step 2: Run test to verify it fails**

Run: `npm test -- wechatStatus.test.js`
Expected: FAIL until the helper exists.

**Step 3: Write minimal implementation**

Add a frontend helper and connect the WeChat settings tab to the backend status endpoint.

**Step 4: Run test to verify it passes**

Run: `npm test -- wechatStatus.test.js`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 4: Add homepage reminder card

**Files:**
- Modify: `frontend/src/App.vue`
- Optionally create: `frontend/src/stores/systemStatus.js`

**Step 1: Write the failing check**

Define the expected UI:

- reminder when unconfigured
- reminder when configured but unvalidated
- no reminder when validated successfully

**Step 2: Run check to verify it fails**

Manual inspection of current UI should show no WeChat readiness reminder.

**Step 3: Write minimal implementation**

Add a homepage-level reminder card with action to jump to the WeChat settings tab.

**Step 4: Run test to verify it passes**

Run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 5: Add test-message assignee selection flow in Settings

**Files:**
- Modify: `frontend/src/views/Settings.vue`
- Modify: `frontend/src/stores/assignee.js`

**Step 1: Write the failing check**

Define the required behavior:

- no test target when no `openid`-ready assignee exists
- selectable target when one exists
- success/failure feedback shown after API response

**Step 2: Run check to verify it fails**

Manual inspection shows no target selection or test-message action.

**Step 3: Write minimal implementation**

Add:

- assignee list loading for test selection
- send-test-message action
- success and failure messaging

**Step 4: Run test to verify it passes**

Run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 6: Update docs and record credential blockers honestly

**Files:**
- Create or modify: `docs/wechat-push-setup.md`
- Modify: `docs/system-positioning.md`

**Step 1: Write the failing check**

List the doc topics that must exist:

- required公众号 fields
- `openid` binding requirement
- test-message workflow
- distinction between configured and validated
- reminder that live delivery still depends on real credentials

**Step 2: Run check to verify it fails**

Review current docs manually.
Expected: This guidance is not yet documented.

**Step 3: Write minimal implementation**

Add and update docs accordingly.

**Step 4: Run check to verify it passes**

Review the docs and confirm the new guidance exists.

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 7: Run full verification and state real external blockers

**Files:**
- Review: backend and frontend tests

**Step 1: Run backend verification**

Run: `pytest -q`
Expected: PASS

**Step 2: Run frontend verification**

Run: `npm test`
Expected: PASS

**Step 3: Run frontend build**

Run: `npm run build`
Expected: PASS

**Step 4: Record blocker state honestly**

If no real WeChat Official Account credentials or real assignee `openid` are available:

- state that internal guidance flow is complete
- state that test-message and work-order push are verified only through mocks and local failure states
- do not claim live公众号 delivery is complete
