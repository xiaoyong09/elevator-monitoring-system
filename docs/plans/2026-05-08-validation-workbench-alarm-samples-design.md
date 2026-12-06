# Validation Workbench Alarm Samples Design

## Goal

Extend the field validation workbench so operators can turn real alarm records into validation samples and export a Markdown report for site acceptance evidence.

This phase keeps the current file-backed manifest model. It does not add video replay, frame annotation, or automatic recognition re-runs.

## Context

Phase 1 added:

- `backend/services/validation_workbench_service.py` for safe JSON manifest storage.
- `backend/api/validation.py` for manifest load/save/summary/export endpoints.
- `frontend/src/views/ValidationWorkbench.vue` for manual sample editing.
- Helper and API tests for the workbench route.

The existing alarm API already supports:

- `GET /api/alarms?limit=...` for recent alarms.
- `GET /api/alarms/{alarm_id}` for a single alarm.
- Runtime alarm service injection in tests.

Alarm records contain enough information to draft a validation sample: alarm id, elevator, alarm type, occurrence time, description, location, images, and extra data.

## Considered Approaches

### Recommended: Draft Samples From Existing Alarm Records

Add one backend endpoint that loads an alarm by id, converts it to a normalized sample, appends it to a manifest, and returns the updated manifest plus summary. Add a frontend dialog that lists recent alarms and calls this endpoint.

Trade-offs:

- Fastest to use in field trials.
- Avoids database schema changes.
- Keeps sample provenance in the manifest.
- Still depends on operators to review `expected` and notes after adding the sample.

### Alternative: Frontend-Only Drafting

Let the frontend fetch alarms and append a sample locally, then rely on the existing save endpoint.

Trade-offs:

- Less backend work.
- More duplication of sample-mapping rules in the browser.
- Harder to enforce consistent alarm provenance.

### Alternative: Validation Database Tables

Create database tables for manifests, samples, and alarm links.

Trade-offs:

- Better long-term audit trail.
- Too heavy for the immediate field validation workflow.
- Requires migrations and more integration tests.

## Selected Design

Use the recommended backend-owned drafting path.

The validation service adds:

- `append_alarm_sample(manifest_name, alarm)` to load or create the manifest, append a draft sample, persist it, and return the standard manifest response.
- `build_alarm_sample(alarm, existing_samples)` to create a stable, unique sample id and preserve provenance fields.
- `export_markdown_report(manifest_name)` to render a compact Markdown report from the manifest and computed summary.

The API adds:

- `POST /api/validation/manifests/{manifest_name}/samples/from-alarm/{alarm_id}`
- `GET /api/validation/manifests/{manifest_name}/report.md`

The POST route uses the existing `require_write_access` dependency and the runtime alarm service. If the alarm service is missing, return `500`; if the alarm id is unknown, return `404`; if the manifest name is unsafe, return `400`.

## Sample Mapping

An alarm-derived sample should default to:

- `sample_id`: `alarm-{alarm.id}`; append `-2`, `-3`, etc. if needed.
- `alarm_type`: alarm type value.
- `source`: first alarm image path when available, otherwise empty.
- `expected`: `true`, because a real alarm record should be reviewed as a positive field event by default.
- `predicted`: `true`, because the system emitted an alarm.
- `notes`: compact provenance text with elevator name, occurrence time, location, and description.
- `alarm_id`, `elevator_id`, `elevator_name`, `occurred_at`: preserved for traceability.

The manifest normalizer should preserve these provenance fields while still tolerating older manually-entered rows.

## Markdown Report

The Markdown export should include:

- Site metadata.
- Summary metrics and warning text.
- A sample table with id, type, source, expected, predicted, notes, and linked alarm id when present.
- A short caution that small sample sets are for field evidence, not formal recognition-rate claims.

The route returns `text/markdown; charset=utf-8` with a filename such as `default-validation-report.md`.

## Frontend

Enhance `ValidationWorkbench.vue` with:

- A "from alarm" action in the sample toolbar.
- A dialog/table for recent alarms with id, elevator, alarm type, time, status, and description.
- Add-selected action that calls the new POST route and applies the returned manifest.
- A Markdown export button that downloads `report.md`.

Keep the layout dense and operational. The workbench remains the first screen; no landing page or explanatory hero is needed.

## Testing

Backend:

- Service creates an alarm-derived sample with provenance fields.
- Duplicate alarm sample ids are made unique.
- POST route appends a sample and persists it.
- POST route returns `404` for a missing alarm.
- Markdown route returns `text/markdown` and includes summary/sample content.
- Write-token protection covers the new POST route.

Frontend:

- Helper normalizes provenance fields.
- Helper creates report filenames.
- Page compiles with the new dialog and buttons.

Final verification:

- `pytest tests/backend/test_validation_workbench_api.py -q --basetemp .pytest_tmp_validation_workbench_phase2_target`
- `pytest tests/backend -q --basetemp .pytest_tmp_validation_workbench_phase2`
- `npm.cmd test`
- `npm.cmd run build`

## Non-Goals

- Re-running detection from source media.
- Uploading videos or images from the workbench.
- Editing alarm records from the validation page.
- Making formal recognition-rate claims from small samples.
