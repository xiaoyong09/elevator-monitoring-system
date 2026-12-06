# Validation Workbench Acceptance Package Design

## Goal

Complete three field-validation workflow upgrades:

1. Preview alarm evidence from validation samples.
2. Export an acceptance package with report, raw JSON, and evidence index.
3. Capture reviewer and reviewed time for confirmed or excluded samples.

The implementation stays file-backed and uses the existing validation manifest. No database migration is needed.

## Context

The current workbench can:

- Create validation samples manually.
- Create samples from alarm records.
- Exclude pending or excluded samples from recognition metrics.
- Export JSON and Markdown reports.

The alarm API already provides `GET /api/alarms/{alarm_id}` and `GET /api/alarms/{alarm_id}/images/{image_index}`. The validation page can use those routes for evidence preview without adding a new media subsystem.

## Selected Design

### Evidence Preview

Add a compact "preview" action in each sample row.

When the row has `alarm_id`, the frontend loads the alarm detail from `/api/alarms/{alarm_id}` and shows:

- Alarm id, elevator, type, status, occurred time, location, and description.
- Sample source and notes.
- Alarm images using the existing image route when `alarm.images` is not empty.

When the row has no `alarm_id`, the preview still shows sample source and notes. This keeps manual samples inspectable.

### Acceptance Package

Add a backend ZIP export route:

`GET /api/validation/manifests/{manifest_name}/acceptance-package.zip`

The ZIP contains:

- `<manifest>-validation-report.md`
- `<manifest>-validation-export.json`
- `<manifest>-evidence-index.md`
- `<manifest>-evidence-index.json`

The first version exports an evidence index, not binary media copies. This is deliberate: image files may live under runtime-specific paths, and a stable index is safer for field acceptance than silently missing files.

### Reviewer Audit Fields

Add optional sample fields:

- `reviewer`
- `reviewed_at`

Also add a manifest-level `reviewer`, used as the default reviewer name in the UI.

Frontend behavior:

- The page shows a `复核人` input in the manifest header.
- When the operator changes a sample to `已确认` or `已排除`, the row gets `reviewer` from the manifest-level reviewer if empty and `reviewed_at` as the current ISO timestamp.
- Changing a row back to `待复核` clears `reviewed_at` but leaves reviewer editable.

Backend behavior:

- Normalize and preserve `reviewer` and `reviewed_at`.
- Include the fields in Markdown report and acceptance package evidence index.

## Alternatives Considered

### Store Review History

Full audit history would capture every status transition. It is stronger, but too heavy for this stage and would likely need a database table.

### Copy Images Into ZIP

This sounds convenient, but file access depends on runtime roots and alarm image paths. A reliable evidence index is a safer first acceptance package. Binary inclusion can be added later once field storage conventions are stable.

### Dedicated Evidence API

A backend evidence endpoint could assemble sample, alarm, and images in one response. For now, the frontend can compose this from existing endpoints and keep backend scope focused on export artifacts.

## Testing

Backend tests:

- Saving a manifest preserves `manifest.reviewer`, sample `reviewer`, sample `reviewed_at`, and sample `evidence_images`.
- Alarm-derived samples preserve alarm images in `evidence_images`.
- Evidence index Markdown and JSON include sample id, alarm id, source, images, reviewer, and reviewed time.
- Acceptance package ZIP contains report, export JSON, evidence index Markdown, and evidence index JSON.
- Acceptance package route returns `application/zip`.

Frontend tests:

- Helper builds safe alarm image API paths.
- Helper builds acceptance package filename.
- Helper applies review audit fields when status changes.
- Sample normalization preserves reviewer, reviewed time, and evidence images.

Browser smoke:

- Workbench opens.
- Evidence preview dialog opens from a sample row.
- Acceptance package button exists.
- No browser console warnings or errors.

## Non-Goals

- Binary evidence copying into the ZIP.
- Immutable audit trail.
- User account integration.
- Batch review operations.
