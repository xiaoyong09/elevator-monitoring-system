# Alarm Evidence Package Design

## Goal

Add one-click alarm evidence packaging so operators can export a single ZIP from the alarm detail view and hand it to field support, management, or later review without manually collecting screenshots and notes.

## Context

The project already has most of the raw material:

- alarms already persist a primary snapshot in `alarm.images`
- nearby evidence frames are already captured into `alarm.extra_data.evidence_frames`
- detection stats are already frozen into `alarm.extra_data.detection_snapshot`
- work orders already track assignment, reminders, notes, and timeline
- audit logging already records alarm handling actions
- the validation workbench already has proven ZIP export code for evidence bundles

What is missing is a field-facing export surface for a single real alarm.

Today an operator can view the screenshot, see the linked work order, and inspect the audit page, but cannot export one coherent package.

## Approaches Considered

### 1. Add a thin ZIP route directly inside `backend/api/alarms.py`

Fastest to ship, but it would mix routing, file collection, markdown rendering, and archive assembly in one place.

### 2. Add a dedicated alarm evidence packaging service and keep the route thin

Recommended.

This keeps packaging logic testable, lets us reuse the validation workbench packaging patterns, and gives us a clean place to add more package contents later such as audio clips or push delivery receipts.

### 3. Persist generated packages on disk as reusable artifacts

Not chosen for this round.

It adds lifecycle questions like cleanup, cache invalidation, naming, and stale-data handling. For now we only need on-demand export.

## Selected Design

Use a new backend service that builds an in-memory ZIP for one alarm on demand, and add a small frontend download action in the alarm detail dialog.

### Backend

Add a service such as `AlarmEvidencePackageService` that accepts:

- the target `alarm`
- optional related `work_order`
- matching audit events
- local evidence file references from `alarm.images`

It returns ZIP bytes with these contents:

- `alarm-summary.json`
- `alarm-summary.md`
- `work-order.json` when a related work order exists
- `audit-events.json`
- `evidence/...` packaged local files referenced by the alarm

The route will be:

- `GET /api/alarms/{alarm_id}/evidence-package.zip`

This route stays read-open, matching the project’s current minimum-security model where alarm history and alarm detail remain readable even when write protection is enabled.

### Package Content

The package should be useful both to humans and to later tooling.

`alarm-summary.json` should include:

- alarm core fields
- snapshot and evidence capture metadata
- detection snapshot payload
- evidence file packaging result
- related work order summary
- audit event count and timestamps
- exported timestamp

`alarm-summary.md` should be the readable handoff note. It should summarize:

- alarm type, elevator, location, occurred time, current status
- whether snapshot/evidence capture succeeded
- evidence file list
- current work-order state and assignee
- recent handling timeline or audit actions

### Evidence File Resolution

Reuse the same local-file assumptions already used by the validation workbench:

- absolute file paths are allowed
- relative paths are resolved from runtime roots
- missing files are reported in metadata rather than crashing the whole export

Do not extract a broad shared packaging abstraction in this round. A small dedicated implementation that mirrors the validation workbench helpers is enough.

### Audit Data

Extend audit reading with an optional `resource_id` filter so the package can include only the exact alarm’s audit records instead of fuzzy text matching.

That same filter can also be exposed through the audit API later without changing the package format again.

### Frontend

Add a download action in the alarm detail dialog, next to the existing screenshot actions.

The frontend should:

- request the ZIP as a blob
- derive a stable filename from alarm id, type, and occurred time
- show loading and error feedback

This round does not add batch export, package preview, background generation, or package history.

## Error Handling

- missing alarm: return `404`
- package generation failure: return `500`
- missing individual evidence files: keep exporting and mark those entries as missing in `alarm-summary.json`
- missing related work order or audit records: export the package anyway with empty sections

## Testing

Backend tests should cover:

- ZIP export for an alarm with snapshot and evidence frames
- ZIP export still succeeding when one referenced evidence file is missing
- related work-order and audit records being included
- `404` for missing alarms

Frontend tests should cover:

- package filename generation
- any new alarm evidence helper logic

Then verify end to end in the browser:

- open an alarm detail
- click package download
- confirm the request succeeds and the route returns a ZIP
