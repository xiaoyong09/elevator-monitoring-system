# Audit Log Context Linking Design

## Goal

Enhance the audit log page so operators can jump into a pre-filtered audit context from an alarm or work order and inspect exactly the related handling history instead of manually rebuilding filters each time.

## Context

The backend audit API already supports:

- action filtering
- resource type filtering
- exact `resource_id` filtering
- fuzzy query filtering

The frontend does not yet expose the exact `resource_id` capability, and the current audit page behaves like a generic list instead of an operator-facing investigation surface.

At the same time:

- alarm detail already has enough context to jump to the related alarm audit records
- work order detail already knows the related `alarm_id`
- evidence package export now depends on the same audit trail being easy to inspect in the UI

## Approaches Considered

### 1. Add route-query-driven contextual filtering to the existing audit page

Recommended.

Reuse the existing page, add exact resource filtering, let other pages deep-link into `/audit` with prefilled query params, and keep the page readable as both a generic audit list and a contextual investigation view.

### 2. Embed mini audit timelines directly into alarm and work-order detail panels

Useful for quick glances, but it duplicates audit fetching, filter state, and formatting logic in multiple views. It also makes broader audit search harder.

### 3. Build a separate “business timeline” view and backend aggregation endpoint

Powerful, but too large for this round. It would duplicate data that already exists in audit logs and create a second history surface to maintain.

## Selected Design

Use the existing audit page as the single history surface and make it context-aware.

### Frontend Audit Page

Enhance `AuditLog.vue` so it can operate in two modes:

- generic browsing mode
- contextual investigation mode

The page should read and write these route query params:

- `action`
- `resource_type`
- `resource_id`
- `query`

When route query is present, the page preloads those filters automatically.

### Filters and Context

Add one new exact-match input:

- `resource_id`

Also add a compact context summary block above the table when any filter is active. It should show the currently applied filter values and provide a one-click clear/reset action.

This keeps the page usable when a user lands from a deep link and needs confidence about what they are looking at.

### Cross-Page Entry Points

Add lightweight navigation links:

- from alarm detail: “查看审计”
- from work order detail: “查看关联审计”

Both should route to:

- `/audit?resource_type=alarm&resource_id=<alarm_id>`

This is deliberate: current audit events are keyed to alarms, not to work orders as a separate resource type.

### Helper Layer

Add small audit route/query helpers in `frontend/src/utils/auditLog.js` so:

- filter parsing stays centralized
- route-building is testable
- alarm/work-order pages do not hand-build query objects repeatedly

This round should not introduce a new store just for audit filters.

## Error Handling

- invalid or empty query params should normalize to empty filters
- failed audit reads should keep the existing fallback notice behavior
- if a deep-linked resource has no matching audit records, the page should still show the active context and an empty-state result

## Testing

Frontend tests should cover:

- building contextual audit route query for an alarm
- normalizing route query into audit filters
- preserving the existing audit summary formatting

Then verify in the browser:

- open alarm detail and jump to audit
- open work-order detail and jump to related audit
- confirm `/audit` loads with the expected prefilled filters
- confirm the audit request includes `resource_id`

