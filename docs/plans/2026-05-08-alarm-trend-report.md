# Alarm Trend Report Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a lightweight alarm trend report to the existing alarm page and make audit-log search understand user-facing Chinese action labels.

**Architecture:** Aggregate alarm history in the backend through a new `/api/alarms/trend` endpoint, then render the result above the current alarm table with shared filters. Keep the UI dense and operational using cards, compact bar rows, and small tables rather than a new charting dependency.

**Tech Stack:** FastAPI, SQLite, Vue 3, Pinia, Element Plus, Pytest, Vitest.

---

### Task 1: Backend Trend Aggregation And Audit Query Tests

**Files:**
- Modify: `tests/backend/test_audit_logging.py`
- Modify: `tests/backend/test_delivery_smoke_flow.py`

**Step 1: Write the failing tests**

Add tests that verify:

- `/api/alarms/trend` returns daily series, summary totals, and top elevators for seeded alarms,
- `status` and `alarm_type` filters narrow the report,
- `/api/audit/logs?query=系统配置更新` can match `config.update`.

**Step 2: Run test to verify it fails**

Run:

- `pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_audit_logging.py -q`

Expected: FAIL because the trend endpoint and localized audit query matching do not exist yet.

**Step 3: Write minimal implementation**

- Add database-level aggregation helpers.
- Expose them through `AlarmService`.
- Add `/api/alarms/trend`.
- Extend audit search matching with action-label aliases.

**Step 4: Run test to verify it passes**

Run:

- `pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_audit_logging.py -q`

Expected: PASS.

### Task 2: Frontend Trend Report Tests

**Files:**
- Create: `frontend/tests/alarmTrend.test.js`
- Modify: `frontend/src/router/index.test.js`

**Step 1: Write the failing tests**

Add tests that verify:

- trend helpers normalize series and compute max values safely,
- router coverage still reflects the chosen navigation shape if it changes.

**Step 2: Run test to verify it fails**

Run:

- `npm.cmd test -- --run frontend/tests/alarmTrend.test.js frontend/src/router/index.test.js`

Expected: FAIL because the trend helper module does not exist yet.

**Step 3: Write minimal implementation**

- Add the helper module used by the page for display normalization.
- Update route tests only if navigation changes are introduced.

**Step 4: Run test to verify it passes**

Run:

- `npm.cmd test -- --run frontend/tests/alarmTrend.test.js frontend/src/router/index.test.js`

Expected: PASS.

### Task 3: Alarm Page Wiring

**Files:**
- Modify: `frontend/src/stores/alarm.js`
- Create: `frontend/src/utils/alarmTrend.js`
- Modify: `frontend/src/views/AlarmList.vue`

**Step 1: Load trend data**

- Add a store method or local page loader for `/api/alarms/trend`.
- Reuse the page’s status/type filters and add a days selector.

**Step 2: Render the report**

- Add summary cards,
- add compact daily trend bars,
- add type/status breakdown,
- add top-elevator ranking,
- keep the existing alarm table and action flow intact.

**Step 3: Wire refresh behavior**

- Refresh the report when filters change,
- refresh it after alarm status actions complete,
- keep loading states scoped to the report.

**Step 4: Run targeted verification**

Run:

- `npm.cmd test -- --run frontend/tests/alarmTrend.test.js`
- `npm.cmd run build`

Expected: PASS.

### Task 4: Full Verification

**Files:**
- No code changes expected.

**Step 1: Backend**

Run:

- `pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_audit_logging.py -q`

Expected: PASS.

**Step 2: Frontend**

Run:

- `npm.cmd test -- --run`
- `npm.cmd run build`

Expected: PASS.

**Step 3: Browser smoke**

Verify:

- settings alarm tab shows the new auto-reminder controls without warnings,
- audit page loads and Chinese search terms work,
- alarms page shows the trend report and stays usable on refresh/filter/action flows.
