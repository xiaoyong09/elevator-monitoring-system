# Validation Workbench Design

## Goal

Add a field validation workbench that lets operators maintain alarm validation samples, summarize recognition results, and export evidence-ready JSON without leaving the web UI.

The first version is intentionally narrow: manual sample registration, manifest read/write, validation summary, and JSON export. It does not replay video, run detection on uploaded media, or claim field recognition rates from small sample sets.

## Current Context

The project already has:

- `scripts/validation_summary.py`, which computes sample counts, precision, accuracy, recall, false-positive rate, false-negative rate, and sample-size warnings from a manifest.
- `data/validation/manifest.example.json`, which defines the current manifest shape.
- `data/validation/logs/validation-summary.final.json`, which shows the current evidence gap: only two example samples and explicit warnings that the data is not enough for field-rate claims.
- A Vue 3 + Pinia + Element Plus frontend with route-based pages.
- A FastAPI backend with runtime context, write-token protection for mutation routes, and tests around field docs, deployment readiness, and validation summary.

## Recommended Approach

Create a lightweight validation feature around the existing manifest format:

- Backend owns safe manifest storage under `data/validation`.
- Backend exposes API endpoints to list, read, save, summarize, and export validation manifests.
- Frontend adds a "验证工作台" page where operators edit sample rows and view computed statistics.
- The page highlights sample warnings clearly so users do not confuse a tiny sample set with a formal recognition-rate report.

This keeps the feature useful for the next site trial while avoiding a large video annotation or detection replay subsystem.

## Architecture

### Backend

Add a small service module, tentatively `backend/services/validation_workbench_service.py`.

Responsibilities:

- Resolve manifest paths safely under `data/validation`.
- Create a default manifest if the requested manifest does not exist.
- Load and save manifest JSON.
- Normalize and lightly validate sample records.
- Delegate statistics to `scripts.validation_summary.summarize_manifest`.
- Build an export payload containing manifest content plus computed summary.

Add API routes in `backend/api/validation.py`:

- `GET /api/validation/manifests`
- `GET /api/validation/manifests/{manifest_name}`
- `PUT /api/validation/manifests/{manifest_name}`
- `POST /api/validation/manifests/{manifest_name}/summary`
- `GET /api/validation/manifests/{manifest_name}/export`

Mutation routes use existing `require_write_access`.

### Frontend

Add a route `/validation` and a page `frontend/src/views/ValidationWorkbench.vue`.

The page should show:

- Manifest metadata: site name, captured date, notes.
- Editable sample table: sample id, alarm type, source path, expected, predicted, notes.
- Summary area: total samples, positive/negative sample counts, precision, recall, accuracy, false positive rate, false negative rate, warning text.
- Actions: load, save, add sample, remove sample, refresh summary, export JSON.

Use existing `apiClient`, Element Plus controls, and Pinia only if shared state becomes useful. For MVP, local page state is enough.

## Data Flow

1. Page opens `/api/validation/manifests/default`.
2. Backend creates or loads `data/validation/default.json`.
3. User edits rows locally.
4. User clicks save.
5. Frontend sends the manifest to the backend.
6. Backend writes JSON and returns the normalized manifest plus summary.
7. Frontend displays the summary and warning messages.
8. User can export JSON for delivery evidence.

## Error Handling

- Path traversal and invalid manifest names return `400`.
- Malformed JSON or invalid payloads return `422` or `400` with a clear message.
- Missing sample fields are normalized where reasonable, but `sample_id`, `alarm_type`, `expected`, and `predicted` must stay explicit in saved rows.
- Summary warnings from `validation_summary.py` are surfaced without hiding them behind success messages.
- Read errors on the frontend should preserve current unsaved rows and show an Element Plus message.

## Testing

Backend tests:

- Loading a missing manifest creates a default manifest.
- Saving a manifest persists and returns summary fields.
- Unsafe manifest names are rejected.
- Export includes both manifest and summary.
- API mutation routes respect write-token protection.

Frontend tests:

- Pure helper tests for sample normalization and summary formatting.
- Build check for the new route and view.

Final verification:

- `pytest tests/backend -q --basetemp .pytest_tmp_validation_workbench`
- `npm.cmd test`
- `npm.cmd run build`

## Explicit Non-Goals For MVP

- Video upload and binary file management.
- Automatic detection replay from stored videos.
- Frame-level annotation.
- Database schema changes.
- Formal recognition-rate claims.

Those can be added after one or two real site trials produce enough sample workflow evidence.
