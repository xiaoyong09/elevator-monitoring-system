# Work Order Audit Timeline Design

## Goal

Make work-order audit context easier to read by adding a business-oriented grouped timeline view on the existing audit page.

## Context

The audit page already supports:

- exact `resource_type` and `resource_id` filtering
- work-order-specific audit events
- a raw table view that is useful for search and debugging

After the last round, operators can jump from a work order into `/audit?resource_type=work_order&resource_id=<work_order.id>`.

That solves traceability, but the page still reads like a low-level log table. For work-order handling, operators usually want to answer:

- who was assigned
- whether notification succeeded
- which status the work order is currently in
- whether there were reminders or processing notes

Those questions map better to a grouped timeline than to scanning a flat table.

## Approaches Considered

### 1. Keep the raw audit table only and improve detail copy

Lowest effort, but it still leaves operators mentally reconstructing the work-order lifecycle from individual rows.

### 2. Add a grouped business timeline above the existing table

Recommended.

Reuse current audit events, derive grouped work-order cards in the frontend, and keep the raw table below as a secondary forensic surface.

### 3. Replace the table entirely with a timeline-only audit page

This would simplify the main view, but it throws away the generic audit browsing surface and makes cross-resource audit work less flexible.

## Selected Design

When the audit page is in `resource_type = work_order` context, show a grouped work-order timeline section above the existing table.

### Grouping Rules

- group audit events by `resource_id`
- sort groups by latest event timestamp descending
- sort timeline items inside each group by timestamp ascending

### Group Summary

Each group should show a compact header with:

- work-order resource name or id
- elevator name if present
- latest known status if present
- assignee name if present
- latest event time

### Timeline Items

Each timeline item should show:

- event time
- action label
- human-readable detail summary

This should be derived entirely from the existing audit payload and helper functions already used by the table.

### Page Behavior

- when `resource_type !== work_order`, the page keeps its existing generic list behavior
- when `resource_type === work_order`, the page shows grouped timeline cards plus the raw table
- when `resource_type === work_order` and `resource_id` is exact, the grouped section naturally collapses to a single business timeline

### Scope Boundaries

This round should not:

- add a backend aggregation endpoint
- add a new route or page
- add a store just for audit grouping

## Error Handling

- invalid or partial event details should still render with fallback values
- empty grouped results should fall back cleanly to the existing empty state
- if timestamps are malformed, keep stable ordering by treating them conservatively rather than crashing render

## Testing

Frontend tests should cover:

- grouping work-order audit events by `resource_id`
- ordering groups by latest event
- ordering timeline entries inside a group by timestamp

Verification should include:

- targeted frontend tests
- full frontend test run
- frontend production build
- browser smoke for `/audit?resource_type=work_order&resource_id=<id>`
