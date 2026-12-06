# Work Order Audit Design

## Goal

Make work orders a first-class audit resource so operators can inspect the full work-order lifecycle from the work-order page instead of jumping into the related alarm timeline.

## Context

The current audit page already supports exact filtering by `resource_type` and `resource_id`, and the alarm detail page now deep-links correctly into alarm audit context.

Work orders still reuse `alarm_id` for audit jumps. That creates two problems:

- the work-order detail page does not show work-order-specific actions such as assignment, reminder, and processing notes
- operators have to infer work-order progress from alarm audit records that were never designed to carry the full work-order lifecycle

The backend already has a natural integration point: `WorkOrderService` owns creation, assignment, reminders, notes, and status transitions.

## Approaches Considered

### 1. Keep linking work orders to related alarm audit

Low effort, but it preserves the current mismatch. Work-order operations remain invisible unless they are separately copied into alarm audit records.

### 2. Add work-order-specific audit records while keeping the existing audit page

Recommended.

Treat `work_order` as its own audit `resource_type`, log lifecycle mutations inside `WorkOrderService`, and update the existing audit page helpers so work-order detail jumps into `/audit?resource_type=work_order&resource_id=<work_order.id>`.

### 3. Build a separate work-order history page

This would work, but it duplicates list rendering, filtering, and operator investigation flow that the existing audit page already handles well.

## Selected Design

Use `resource_type = work_order` and `resource_id = <work_order.id>` for all work-order lifecycle audit events.

### Backend Audit Model

Record these actions:

- `work_order.create`
- `work_order.assign`
- `work_order.dispatch`
- `work_order.remind`
- `work_order.note`
- `work_order.update_status`

Each record should include enough details for audit summaries and debugging:

- `alarm_id`
- `elevator_id`
- `elevator_name`
- `work_order_type`
- `assignee_name`
- `operator_name`
- `note`
- `from_status`, `to_status`
- `from_assignee_name`, `to_assignee_name`
- `message_status`, `message_error`, `message_id`
- `trigger` where useful (`create_dispatch`, `assign_dispatch`, `manual_reminder`, `auto_reminder`)

### Service Ownership

`WorkOrderService` should be the single place that emits work-order audit records. The API layer only needs to pass `request` through mutating endpoints so actor metadata remains accurate.

This keeps audit behavior close to the actual state change and avoids duplicating audit logic in routes.

### Frontend Behavior

Update audit helpers so work orders build route queries with:

- `resource_type = work_order`
- `resource_id = work_order.id`

Also extend the audit helper labels and detail summary formatting so work-order actions read cleanly in the audit list.

The work-order detail drawer should:

- link to the work-order audit context
- guard on missing `work_order.id`, not missing `alarm_id`

Alarm detail remains unchanged and continues to link into alarm audit.

## Error Handling

- If a mutating work-order action fails before persistence, no audit entry should be written.
- If audit logging itself fails unexpectedly, the request should still follow existing application behavior unless the current audit helper already raises. This round should stay consistent with the existing lightweight audit pattern.
- A work-order audit deep link with no matching records should still show the active filters and empty state.

## Testing

Backend tests should prove:

- work-order lifecycle actions emit audit events
- audit API can filter exact `resource_type=work_order` and `resource_id=<work_order.id>`

Frontend tests should prove:

- work-order audit route helper targets `work_order`
- work-order action labels and detail summary formatting are stable

Verification should include:

- targeted backend tests
- targeted frontend tests
- full frontend test run
- frontend production build
