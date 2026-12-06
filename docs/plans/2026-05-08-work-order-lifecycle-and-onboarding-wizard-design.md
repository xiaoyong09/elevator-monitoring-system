# Work Order Lifecycle and Onboarding Wizard Design

**Topic:** Strengthen the internal work-order closure loop and turn elevator setup into a guided onboarding wizard.

**Date:** 2026-05-08

## Background

The current project already has the main ingredients for both features:

- work orders are generated from alarms and persisted
- assignees can be managed and bound to elevators
- WeChat push status is recorded on work orders
- elevator monitoring diagnostics, snapshot, ROI calibration, auto calibration, voice preflight, and WeChat status checks already exist

What is still missing is workflow shape.

For work orders, the data model and list page exist, but operators still lack:

- a strict status flow
- assignment and reassignment actions
- resend and reminder actions
- handling notes and closure trace
- visible timeout risk

For elevator access, the system can diagnose and repair many issues, but the "add elevator" entry point is still a plain form. It assumes the operator already knows the correct sequence for:

- verifying RTSP reachability
- recognizing vendor hints
- confirming the first frame
- drawing ROI
- running calibration
- checking voice and WeChat readiness

That makes field onboarding more fragile than it needs to be.

## Goal

Build two operator-facing workflow upgrades:

1. a closed-loop work-order lifecycle with actionable transitions
2. a guided elevator onboarding wizard that reuses the current diagnostics and configuration capabilities

## Non-Goals

This round does not include:

- background cron reminder delivery
- mobile work-order handling pages
- full login and role permissions
- automatic alarm trend reporting
- audit log UI
- AI-based auto ROI or auto vendor detection beyond current heuristics

## Assumptions

Because the user asked to continue without waiting for more confirmation, this design proceeds with these defaults:

1. work-order timeout reminders are manual but data-driven in this round:
   - the system computes overdue state and highlights it in the UI
   - operators can manually trigger a reminder resend
   - no background scheduler is introduced yet
2. the onboarding wizard creates the elevator record as soon as the operator completes the basic information step, then performs the remaining checks against that saved elevator
3. a partially completed elevator is still a valid draft record; cancellation can be handled later as cleanup work rather than introducing a draft-only storage layer now
4. legacy `acknowledged` work-order records should remain readable, but the new operator flow only exposes:
   - `pending`
   - `notified`
   - `handling`
   - `resolved`
   - `closed`

## Recommended Direction

Use a workflow-wrapper approach rather than inventing parallel infrastructure.

For work orders:

- keep the existing internal work-order model
- add lifecycle metadata, transition rules, timeline events, timeout computation, and action endpoints
- let the backend remain the source of truth for allowable transitions and notification side effects

For elevator onboarding:

- keep the existing elevator, diagnostics, snapshot, ROI, calibration, voice, and WeChat APIs
- add a dedicated wizard page that orchestrates them in sequence
- avoid creating a second configuration system

This is the fastest way to produce visible field value while staying sympathetic to the current codebase.

## Work Order Design

### Status Model

The new primary lifecycle is:

- `pending`: work order exists but has not been successfully dispatched
- `notified`: dispatch or resend succeeded and the assignee has been notified
- `handling`: operator or assignee has started processing
- `resolved`: handling is complete
- `closed`: work order is fully closed

Legacy `acknowledged` data is treated as a compatibility alias of `handling`.

### Transition Rules

Allowed transitions for the operator-facing flow:

- `pending -> notified` through successful dispatch or resend
- `pending -> handling` when processing starts without a successful push
- `notified -> handling`
- `handling -> resolved`
- `resolved -> closed`

Supplementary actions:

- reassignment is allowed before `closed`
- resend or timeout reminder is allowed while not closed
- notes can be added while not closed

This keeps the flow opinionated without blocking real field behavior.

### Persistence Model

The existing `work_orders` table should be expanded conservatively with workflow-focused fields:

- `timeline_json`: serialized event timeline
- `last_reminded_at`
- `reminder_count`

Existing `notes` remains the latest operator-visible summary note for list views. The event timeline becomes the durable audit-style history for:

- assignment changes
- dispatch attempts
- reminders
- status changes
- processing notes

### Timeout Model

Timeout state is computed, not scheduled, in this round.

For each non-terminal work order, the backend derives:

- `timeout_minutes`
- `timeout_due_at`
- `is_overdue`

The timeout anchor is the most recent update time, which is acceptable here because any meaningful operator follow-up should reset the reminder window.

Recommended defaults:

- `pending`: 10 minutes
- `notified`: 15 minutes
- `handling`: 30 minutes

These values can be promoted into system configuration later if needed.

### API Surface

The work-order API should grow from read-only to action-capable:

- `GET /api/work-orders`
- `GET /api/work-orders/{id}`
- `POST /api/work-orders/{id}/assign`
- `POST /api/work-orders/{id}/status`
- `POST /api/work-orders/{id}/remind`
- `POST /api/work-orders/{id}/notes`

Backend rules to enforce:

- validate status transitions centrally
- resolve assignee snapshots from the assignee repository
- record every action in timeline events
- when assignment or reminder triggers a push, record push result but do not fail the whole work order if WeChat delivery fails

### Frontend Work Order UX

The work-order list becomes a light operations console.

It should support:

- filter by status
- visible overdue badge
- inline actions for assign, resend reminder, move to handling, resolve, close
- detail drawer with timeline and latest push result
- processing note entry without leaving the page

The page should stay dense and operational, not modal-heavy or card-heavy.

## Onboarding Wizard Design

### Entry Flow

Replace the current add-elevator dialog entry with a dedicated onboarding wizard route.

Recommended route:

- `/elevators/onboarding`

The "添加电梯" button in the elevator list should route there.

### Wizard Stages

#### 1. Basic Information

Collect:

- elevator name
- RTSP URL
- location
- building and floor
- camera IP and port
- optional assignee
- optional vendor and model hints
- whether the device declares audio support

On continue:

- create the elevator record
- persist any chosen assignee

#### 2. RTSP Check and Vendor Hint

Use existing monitor start plus diagnostics data to present:

- RTSP reachability result
- vendor hint inferred from stream URL or metadata
- diagnostics summary and suggested actions

This stage should make it easy to:

- retry after editing stream info
- accept the suggested vendor into elevator metadata when helpful

#### 3. First Frame Capture

Use the existing snapshot endpoint once diagnostics indicate frame availability.

Show:

- live or latest frame
- capture success or blocking reason

This gives the operator a concrete checkpoint before ROI work.

#### 4. ROI Calibration

Reuse the current ROI drawing model:

- door ROI
- mask ROI
- detection ROI

The wizard should save ROI directly onto the elevator record so the operator does not lose progress between steps.

#### 5. Auto Calibration

Reuse the existing calibration endpoint and summary rendering.

Show:

- whether calibration ran
- resulting parameter values
- changed fields
- door baseline confirmation state

If door-baseline confirmation is required, keep it inside the stage before allowing finish.

#### 6. Voice and WeChat Preflight

Combine existing checks into one readiness page:

- voice preflight for the target elevator
- system-wide WeChat configuration status
- selected assignee WeChat openid readiness

This stage should answer:

- can the device receive audio prompts
- is the current operator console voice path usable
- can work-order notifications reach the intended assignee

### Finish State

The last step should summarize:

- elevator identity
- stream check result
- frame check result
- ROI completeness
- calibration result
- voice readiness
- WeChat readiness

It should provide direct links to:

- elevator detail
- parameter configuration
- elevator list

### Data Flow Strategy

The wizard should orchestrate existing APIs instead of inventing parallel ones wherever possible:

- create or update elevator
- start monitor
- fetch diagnostics
- fetch snapshot
- save ROI through elevator update
- run calibration
- confirm door baseline
- fetch voice preflight
- fetch WeChat status

Only small API extensions should be added when orchestration becomes awkward, for example allowing `assignee_id` during elevator creation.

## Testing Strategy

### Backend

Add tests for:

- work-order status transition validation
- assignment and resend behavior
- overdue computation and reminder counters
- timeline persistence
- elevator creation with assignee binding

### Frontend

Add tests for:

- work-order status display and action availability helpers
- onboarding wizard state transitions and readiness summaries
- ROI and calibration step guards where the page logic is extractable

### Browser Smoke

Verify:

- work-order actions update status and notes without leaving the page
- overdue work orders expose reminder actions
- add-elevator flow now enters the wizard
- wizard can create an elevator, run diagnostics, and reach the readiness summary

## Delivery Notes

This workspace is not a Git repository, so the design is saved locally and not committed.
