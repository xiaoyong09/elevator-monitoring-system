# Work Order Audit Timeline Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a grouped business timeline view for work-order audit context on the existing audit page.

**Architecture:** Keep the current audit API and raw table intact. Derive work-order groups in frontend helpers, render them in `AuditLog.vue` only when `resource_type=work_order`, and leave the raw audit rows visible underneath for debugging and search.

**Tech Stack:** Vue 3, Element Plus, Vue Router, Vitest.

---

### Task 1: Helper Red Tests For Grouped Work-Order Audit

**Files:**
- Modify: `frontend/tests/auditLog.test.js`
- Modify: `frontend/src/utils/auditLog.js`

**Step 1: Write the failing test**

Add a test that:

- feeds mixed work-order audit events into a grouping helper
- expects groups to be split by `resource_id`
- expects groups to be sorted by latest event timestamp descending
- expects timeline items within each group to be sorted ascending

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run tests/auditLog.test.js`

Expected: FAIL because the grouping helper does not exist yet.

**Step 3: Write minimal implementation**

Add helper exports in `frontend/src/utils/auditLog.js` for:

- work-order context detection or grouping
- stable timestamp ordering
- timeline item shaping from existing audit events

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run tests/auditLog.test.js`

Expected: PASS.

### Task 2: Audit Page Grouped Timeline UI

**Files:**
- Modify: `frontend/src/views/AuditLog.vue`

**Step 1: Render grouped work-order timeline cards**

- compute grouped work-order timelines when `filters.resource_type === 'work_order'`
- render a compact grouped section above the existing table
- keep the existing raw table below

**Step 2: Keep scope tight**

- no new route
- no backend changes
- no duplicated summary formatting logic outside shared helpers

**Step 3: Run targeted verification**

Run: `npm.cmd test -- --run tests/auditLog.test.js`

Expected: PASS.

### Task 3: Full Verification

**Files:**
- No code changes expected.

**Step 1: Frontend tests**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`
- `npm.cmd test -- --run`

**Step 2: Frontend build**

Run:

- `npm.cmd run build`

**Step 3: Browser smoke**

Verify:

- `/audit?resource_type=work_order&resource_id=<id>` shows the grouped business timeline
- the raw table still renders
- timeline ordering matches event history
