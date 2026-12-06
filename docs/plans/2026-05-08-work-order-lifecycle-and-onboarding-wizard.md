# Work Order Lifecycle and Onboarding Wizard Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a closed-loop work-order workflow and replace the plain add-elevator form with a guided onboarding wizard that reuses existing diagnostics and calibration capabilities.

**Architecture:** Extend the current work-order backend into a lifecycle-aware service with action endpoints and computed timeout state. Add a dedicated frontend onboarding page that creates an elevator early and then drives existing diagnostics, snapshot, ROI, calibration, voice, and WeChat APIs as sequential steps.

**Tech Stack:** FastAPI, SQLite, Python dataclasses, Vue 3, Pinia, Element Plus, Vitest, pytest, Playwright.

---

### Task 1: Work Order Backend Lifecycle Contract

**Files:**
- Modify: `tests/backend/test_work_order_flow.py`
- Modify: `backend/models/work_order.py`
- Modify: `backend/services/database.py`
- Modify: `backend/repositories/work_order_repository.py`
- Modify: `backend/services/work_order_service.py`
- Modify: `backend/api/work_orders.py`

**Step 1: Write the failing tests**

Add backend tests that assert:

- a work order can be assigned or reassigned to an assignee
- successful assignment notification moves `pending` work orders to `notified`
- lifecycle transitions allow `pending/notified -> handling -> resolved -> closed`
- invalid transitions are rejected
- processing notes are appended to a persisted timeline
- overdue metadata and reminder counters are returned

**Step 2: Run the targeted backend tests to verify they fail**

Run: `pytest tests/backend/test_work_order_flow.py -q`

Expected: FAIL because the action endpoints, timeline fields, and transition logic do not exist yet.

**Step 3: Write the minimal implementation**

Implement:

- lifecycle-compatible work-order fields and compatibility parsing
- timeline serialization in SQLite
- service methods for assign, transition, remind, and add note
- computed timeout fields in serialized responses
- FastAPI endpoints for those actions

**Step 4: Run the targeted backend tests to verify they pass**

Run: `pytest tests/backend/test_work_order_flow.py -q`

Expected: PASS.

### Task 2: Work Order Frontend Operations Console

**Files:**
- Modify: `frontend/src/stores/workOrder.js`
- Modify: `frontend/src/utils/workOrderStatus.js`
- Modify: `frontend/src/views/WorkOrderList.vue`

**Step 1: Write the failing frontend tests**

Add or extend frontend tests to cover:

- new status text and tag handling
- overdue highlighting helpers
- store action methods for assign, status transition, reminder, and notes

**Step 2: Run the targeted frontend tests to verify they fail**

Run: `npm.cmd test -- --run src/utils/workOrderStatus.test.js`

Expected: FAIL because the new helper coverage or behaviors do not exist yet.

**Step 3: Write the minimal implementation**

Implement:

- store methods for work-order actions
- status helper coverage for the new lifecycle
- list-page controls for assignment, resend reminder, handling notes, and state transitions
- detail drawer timeline and overdue indicators

**Step 4: Run the targeted frontend tests to verify they pass**

Run: `npm.cmd test -- --run src/utils/workOrderStatus.test.js`

Expected: PASS.

### Task 3: Elevator Creation Contract for Wizard

**Files:**
- Modify: `tests/backend/test_elevator_api_contract.py`
- Modify: `backend/api/elevators.py`
- Modify: `backend/services/elevator_service.py`

**Step 1: Write the failing tests**

Add backend tests that assert:

- elevator creation accepts `assignee_id`
- the created elevator round-trips assignee binding
- wizard-friendly metadata can be updated immediately after creation without breaking existing behavior

**Step 2: Run the targeted backend tests to verify they fail**

Run: `pytest tests/backend/test_elevator_api_contract.py -q`

Expected: FAIL because create-elevator does not currently accept or persist `assignee_id`.

**Step 3: Write the minimal implementation**

Extend the create request and service path to support assignee binding during creation while preserving existing defaults.

**Step 4: Run the targeted backend tests to verify they pass**

Run: `pytest tests/backend/test_elevator_api_contract.py -q`

Expected: PASS.

### Task 4: Onboarding Wizard Backend Readiness Coverage

**Files:**
- Modify: `tests/backend/test_config_voice_api.py`
- Modify: `tests/backend/test_monitor_diagnostics_api.py` if needed
- Modify: `backend/api/config.py` only if a small readiness helper is required

**Step 1: Write the failing tests**

Add tests that assert the existing readiness endpoints can support the wizard flow, including:

- voice preflight for a selected elevator
- WeChat status visibility during onboarding
- diagnostics data remaining consumable immediately after newly created elevators are started

**Step 2: Run the targeted backend tests to verify they fail only when a missing contract exists**

Run: `pytest tests/backend/test_config_voice_api.py tests/backend/test_monitor_diagnostics_api.py -q`

Expected: FAIL only if the wizard needs a small backend extension; otherwise skip to implementation with the green baseline preserved.

**Step 3: Write the minimal implementation**

Add only the smallest helper fields or request handling needed for the wizard summary.

**Step 4: Run the targeted backend tests to verify they pass**

Run: `pytest tests/backend/test_config_voice_api.py tests/backend/test_monitor_diagnostics_api.py -q`

Expected: PASS.

### Task 5: Onboarding Wizard Frontend Flow

**Files:**
- Create: `frontend/src/views/ElevatorOnboardingWizard.vue`
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/views/ElevatorList.vue`
- Modify: `frontend/src/stores/elevator.js`
- Modify: `frontend/src/stores/assignee.js` only if a small helper improves wizard ergonomics
- Reuse: `frontend/src/composables/useRoiCanvas.js`
- Reuse: `frontend/src/components/MonitorHealthCard.vue`
- Reuse: `frontend/src/utils/calibrationSummary.js`
- Reuse: `frontend/src/utils/monitorDiagnostics.js`
- Reuse: `frontend/src/utils/voiceTestFeedback.js`

**Step 1: Write the failing frontend tests**

Add wizard-focused tests that cover:

- step progression guards
- basic-info save creating an elevator before diagnostics steps
- readiness summary derivation from diagnostics, calibration, voice, and WeChat inputs

**Step 2: Run the targeted frontend tests to verify they fail**

Run: `npm.cmd test -- --run src/router/index.test.js src/utils/elevatorConfigPayload.test.js`

Expected: FAIL only where new routing or helper coverage is missing.

**Step 3: Write the minimal implementation**

Implement:

- onboarding wizard route and entry button wiring
- stepper-based flow for basic info, RTSP check, first frame, ROI, calibration, and readiness summary
- reuse of existing store actions and APIs
- save and retry loops that keep the operator in one guided surface

**Step 4: Run the targeted frontend tests to verify they pass**

Run: `npm.cmd test -- --run src/router/index.test.js src/utils/elevatorConfigPayload.test.js`

Expected: PASS.

### Task 6: Full Verification

**Files:**
- No code changes expected.

**Step 1: Run backend verification**

Run: `pytest tests/backend/test_work_order_flow.py tests/backend/test_elevator_api_contract.py tests/backend/test_config_voice_api.py -q`

Expected: PASS.

**Step 2: Run frontend verification**

Run:

- `npm.cmd test -- --run`
- `npm.cmd run build`

Expected: PASS.

**Step 3: Run browser smoke**

Verify in the browser:

- work-order page can assign, transition, add note, and resend reminder
- overdue work orders are visibly highlighted
- "添加电梯" enters the onboarding wizard
- the wizard can create an elevator, run diagnostics, display first-frame status, save ROI, run calibration, and show voice or WeChat readiness without leaving the flow

### Task 7: Wrap-Up Notes

**Files:**
- Modify if needed: `docs/plans/2026-05-08-work-order-lifecycle-and-onboarding-wizard-design.md`

**Step 1: Re-read the design and compare against delivered behavior**

Check:

- all five work-order statuses are present
- assignment, reminder, and notes are visible end-to-end
- onboarding uses guided steps instead of the old flat add form

**Step 2: Record any intentional gaps**

If background auto-reminders or draft cleanup remain deferred, state that clearly in the final handoff rather than silently implying they exist.
