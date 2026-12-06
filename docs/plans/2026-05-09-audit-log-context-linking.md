# Audit Log Context Linking Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Turn the audit log page into a context-aware investigation surface that can be opened directly from alarms and work orders with exact resource filters applied.

**Architecture:** Reuse the existing audit list page and frontend audit helpers. Add exact `resource_id` filtering, route-query normalization, and thin navigation actions from alarm/work-order detail views instead of creating a new history page or duplicate embedded timelines.

**Tech Stack:** Vue 3, Vue Router, Element Plus, Axios, Vitest.

---

### Task 1: Audit Helper Red Tests

**Files:**
- Modify: `frontend/tests/auditLog.test.js`

**Step 1: Write the failing tests**

Add tests that verify:

- route query can be normalized into audit filters
- an alarm audit link query is built as `resource_type=alarm` plus exact `resource_id`
- a work-order audit link query reuses `alarm_id`

**Step 2: Run test to verify it fails**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`

Expected: FAIL because the helper functions do not exist yet.

**Step 3: Write minimal implementation**

- extend `frontend/src/utils/auditLog.js` with route-query helper functions

**Step 4: Run test to verify it passes**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`

Expected: PASS.

### Task 2: Audit Page Context Wiring

**Files:**
- Modify: `frontend/src/views/AuditLog.vue`

**Step 1: Add route-driven filters**

- read `route.query`
- initialize filters from query
- include `resource_id` in request params
- add a reset path that clears both local filters and route query

**Step 2: Add context summary UI**

- show active filter chips or summary text when any audit filter is applied
- add a clear-context action

**Step 3: Run targeted verification**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`

Expected: PASS.

### Task 3: Alarm and Work Order Entry Points

**Files:**
- Modify: `frontend/src/views/AlarmList.vue`
- Modify: `frontend/src/views/WorkOrderList.vue`

**Step 1: Add audit navigation actions**

- alarm detail adds a “查看审计” button
- work-order detail adds a “查看关联审计” button
- both navigate through the shared audit helper query builder

**Step 2: Keep scope tight**

- do not add a new backend endpoint
- do not add embedded timelines in these pages

**Step 3: Run targeted verification**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`
- `npm.cmd run build`

Expected: PASS.

### Task 4: Full Verification

**Files:**
- No code changes expected.

**Step 1: Frontend tests**

Run:

- `npm.cmd test -- --run`

Expected: PASS.

**Step 2: Frontend build**

Run:

- `npm.cmd run build`

Expected: PASS.

**Step 3: Browser smoke**

Verify:

- alarm detail can open audit page with exact alarm context
- work-order detail can open audit page with exact related alarm context
- audit page request includes `resource_id`
- active context is visible after navigation

