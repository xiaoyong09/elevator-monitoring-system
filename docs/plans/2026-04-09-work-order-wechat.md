# Work Order and WeChat Push Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Automatically create an internal work order when a trap or door-block alarm occurs and attempt to notify the assigned responsible person through WeChat Official Account template or subscription messages.

**Architecture:** Add a minimal assignee model, a work-order model, and a WeChat notification service. Keep work orders internal and make WeChat delivery an external dispatch action whose success or failure is recorded but never blocks alarm or work-order creation.

**Tech Stack:** Python 3.12, FastAPI, SQLite, Vue 3, Pinia, Element Plus, HTTP client integration for WeChat API

---

### Task 1: Add failing backend tests for assignees and work orders

**Files:**
- Create: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing test**

Add tests that expect:

- assignee persistence
- elevator-to-assignee binding
- alarm-triggered work-order creation

Example shape:

```python
def test_alarm_creates_work_order_with_assignee(...):
    ...
    assert work_orders[0]["alarm_id"] == alarm_id
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: FAIL because work-order models and APIs do not exist yet.

**Step 3: Write minimal implementation**

Only add the smallest model or persistence surface needed for the first test.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 2: Add assignee model, persistence, and API

**Files:**
- Create: `backend/models/assignee.py`
- Modify: `backend/services/database.py`
- Create: `backend/api/assignees.py`
- Modify: `backend/main.py`
- Modify: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing test**

Add tests for:

- create assignee
- list assignees
- update assignee

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: FAIL until assignee persistence and API exist.

**Step 3: Write minimal implementation**

Add a minimal assignee table and REST endpoints.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 3: Add elevator-to-assignee binding

**Files:**
- Modify: `backend/models/elevator.py`
- Modify: `backend/services/database.py`
- Modify: `backend/api/elevators.py`
- Modify: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing test**

Add a test that expects elevator update payloads to accept and persist `assignee_id`.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: FAIL until elevator binding support exists.

**Step 3: Write minimal implementation**

Add `assignee_id` to the elevator model and API update flow.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 4: Add work-order model, persistence, and query API

**Files:**
- Create: `backend/models/work_order.py`
- Modify: `backend/services/database.py`
- Create: `backend/services/work_order_service.py`
- Create: `backend/api/work_orders.py`
- Modify: `backend/main.py`
- Modify: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing test**

Add tests for:

- work-order creation
- list work orders
- get work-order detail

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: FAIL until work-order persistence exists.

**Step 3: Write minimal implementation**

Add the work-order model, table, and basic read/write APIs.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 5: Integrate alarm-triggered work-order creation

**Files:**
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/main.py`
- Modify: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing test**

Add tests proving:

- trap alarms create work orders
- door-block alarms create work orders
- assignee fields are copied into the work order

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: FAIL until the alarm handlers create work orders.

**Step 3: Write minimal implementation**

Integrate work-order creation into alarm creation flow, preserving existing alarm behavior.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 6: Add WeChat notification service and push result recording

**Files:**
- Create: `backend/services/wechat_push_service.py`
- Modify: `backend/models/config.py`
- Modify: `backend/api/config.py`
- Modify: `backend/services/work_order_service.py`
- Modify: `tests/backend/test_work_order_flow.py`

**Step 1: Write the failing test**

Add tests for:

- missing `openid` leaves work order but records failed message state
- successful mocked WeChat push records success state
- failed mocked WeChat push records error info

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: FAIL until the WeChat service exists.

**Step 3: Write minimal implementation**

Add a WeChat push adapter with mocked-test-friendly boundaries.
Token caching can remain minimal for this round as long as the service boundary is clean.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_work_order_flow.py -q`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 7: Add frontend assignee management and elevator binding

**Files:**
- Create: `frontend/src/views/AssigneeList.vue`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/views/ElevatorList.vue`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/utils/api.js`
- Optionally create: `frontend/src/stores/assignee.js`

**Step 1: Write the failing test**

Add a small store-level or helper-level test that proves assignee list fetch or binding payload shape.

**Step 2: Run test to verify it fails**

Run: `npm test`
Expected: FAIL until assignee UI/store support exists if you add the test there.

**Step 3: Write minimal implementation**

Add:

- assignee list page
- assignee create/edit flow
- elevator assignee binding control

Keep the UI simple and focused.

**Step 4: Run test to verify it passes**

Run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 8: Add frontend work-order query pages and alarm linkage

**Files:**
- Create: `frontend/src/views/WorkOrderList.vue`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/views/AlarmList.vue`
- Optionally create: `frontend/src/stores/workOrder.js`

**Step 1: Write the failing test**

Add a helper or store test that proves work-order status and push-status rendering logic.

**Step 2: Run test to verify it fails**

Run: `npm test`
Expected: FAIL until the rendering helper or store exists.

**Step 3: Write minimal implementation**

Add:

- work-order list page
- work-order detail dialog or panel
- alarm-to-work-order linking from alarm detail

**Step 4: Run test to verify it passes**

Run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 9: Update docs and record credential blocker boundaries

**Files:**
- Modify: `docs/现场联调调试操作说明书.md`
- Modify: `docs/system-positioning.md`
- Create or modify: `docs/wechat-push-setup.md`

**Step 1: Write the failing check**

List documentation topics that must exist:

- assignee binding
- work-order creation
- WeChat credential configuration
- `openid` binding requirement
- push failure does not block work-order creation

**Step 2: Run check to verify it fails**

Review current docs manually.
Expected: This setup is not yet documented.

**Step 3: Write minimal implementation**

Add targeted setup and operator docs.

**Step 4: Run check to verify it passes**

Review the updated docs and confirm all required topics are covered.

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 10: Run full verification and state real blockers

**Files:**
- Review: backend tests
- Review: frontend tests

**Step 1: Run backend verification**

Run: `pytest -q`
Expected: PASS

**Step 2: Run frontend verification**

Run: `npm test`
Expected: PASS

**Step 3: Run frontend build**

Run: `npm run build`
Expected: PASS

**Step 4: Record real WeChat blocker state**

If no real公众号 credentials or `openid` values are available, explicitly record that:

- internal work-order creation is verified
- WeChat push path is verified with mocks only
- live push to real users remains blocked on credentials and account setup
