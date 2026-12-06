# Validation Workbench Live Summary Refresh Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Refresh validation summary cards automatically after review actions without requiring a manual `刷新统计` click.

**Architecture:** Reuse the existing backend summary endpoint and add a small frontend refresh runner that serializes and coalesces repeated refresh requests. Wire review actions to that runner so the cards stay aligned with the current manifest state.

**Tech Stack:** Vue 3, Element Plus, Vitest, existing validation summary API.

---

### Task 1: Summary Refresh Runner

**Files:**
- Modify: `frontend/src/utils/validationWorkbench.test.js`
- Modify: `frontend/src/utils/validationWorkbench.js`

**Step 1: Write the failing test**

Add tests that assert:

- one trigger calls the async refresh once,
- overlapping triggers while the first refresh is pending lead to exactly one extra refresh after completion.

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run src/utils/validationWorkbench.test.js`

Expected: FAIL because the runner helper does not exist.

**Step 3: Write minimal implementation**

Add `createSummaryRefreshRunner(refreshFn)` that:

- runs one request at a time,
- remembers whether another refresh was requested while busy,
- performs one follow-up run if needed.

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run src/utils/validationWorkbench.test.js`

Expected: PASS.

### Task 2: Workbench Wiring

**Files:**
- Modify: `frontend/src/views/ValidationWorkbench.vue`

**Step 1: Wire review actions**

- Create a runner instance around the existing summary refresh call.
- Trigger it after single-row review changes.
- Trigger it after bulk review changes.

**Step 2: Keep UX quiet**

- Reuse the current summary API.
- Avoid duplicate overlapping requests.
- Do not add extra toasts for successful auto-refresh.

**Step 3: Run targeted verification**

Run:

- `npm.cmd test -- --run src/utils/validationWorkbench.test.js`
- `npm.cmd run build`

Expected: PASS.

### Task 3: Full Verification

**Files:**
- No code changes expected.

**Step 1: Frontend full**

Run: `npm.cmd test -- --run`

Expected: PASS.

**Step 2: Browser smoke**

Open `/validation`, perform a bulk review action, and confirm the summary cards update without clicking `刷新统计`.
