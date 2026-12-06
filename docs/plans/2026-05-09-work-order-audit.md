# Work Order Audit Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add first-class work-order audit events and make work-order audit links open the exact work-order audit context.

**Architecture:** Keep the existing audit log page and API, but emit dedicated `work_order` audit events from `WorkOrderService`. Route mutating work-order API calls through the request object so actor metadata is preserved, then update frontend helpers and work-order detail navigation to point at the new resource type.

**Tech Stack:** FastAPI, Python services/repositories, Vue 3, Element Plus, Vitest, Pytest.

---

### Task 1: Backend Red Tests For Work-Order Audit

**Files:**
- Modify: `tests/backend/test_audit_logging.py`

**Step 1: Write the failing tests**

Add coverage that:

- creates or mutates a work order through API/service flows
- verifies `work_order.create`, `work_order.assign`, `work_order.dispatch`, `work_order.note`, `work_order.update_status`, and `work_order.remind`
- verifies `/api/audit/logs` exact filtering with `resource_type=work_order` and `resource_id=<work_order.id>`

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_audit_logging.py -q`

Expected: FAIL because work-order audit events do not exist yet.

**Step 3: Write minimal implementation**

Add work-order audit logging in `backend/services/work_order_service.py` and request plumbing in `backend/api/work_orders.py`.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_audit_logging.py -q`

Expected: PASS.

### Task 2: Frontend Red Tests For Work-Order Audit Query

**Files:**
- Modify: `frontend/tests/auditLog.test.js`

**Step 1: Write the failing tests**

Add coverage that:

- `buildWorkOrderAuditRouteQuery()` returns `resource_type=work_order` and exact `resource_id`
- work-order audit detail summaries include status/assignee/message information cleanly

**Step 2: Run test to verify it fails**

Run: `npm.cmd test -- --run tests/auditLog.test.js`

Expected: FAIL because work-order helpers still point at alarm audit context.

**Step 3: Write minimal implementation**

Update `frontend/src/utils/auditLog.js` to add work-order labels, route helpers, and detail summary formatting.

**Step 4: Run test to verify it passes**

Run: `npm.cmd test -- --run tests/auditLog.test.js`

Expected: PASS.

### Task 3: Work-Order Detail Audit Jump

**Files:**
- Modify: `frontend/src/views/WorkOrderList.vue`

**Step 1: Update navigation**

- change the drawer audit button to use work-order audit context
- change the missing-context warning to key off `work_order.id`

**Step 2: Keep UI scope tight**

- do not add a new page
- do not alter alarm detail linking

**Step 3: Run targeted verification**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`

Expected: PASS.

### Task 4: Final Verification

**Files:**
- No code changes expected.

**Step 1: Backend verification**

Run:

- `pytest tests/backend/test_audit_logging.py -q`
- `pytest tests/backend/test_work_order_flow.py -q`

**Step 2: Frontend verification**

Run:

- `npm.cmd test -- --run tests/auditLog.test.js`
- `npm.cmd test -- --run`
- `npm.cmd run build`

**Step 3: Optional smoke verification**

Verify in browser or API:

- work-order detail opens `/audit?resource_type=work_order&resource_id=<work_order_id>`
- audit API request includes the same exact filters
- work-order lifecycle entries are visible in the audit list
