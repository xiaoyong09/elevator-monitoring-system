# Validation Manifest Draft Design

## Goal

Turn alarm evidence packages into a draft validation manifest so field teams can review real alarm evidence and label it without hand-building JSON.

## Recommended Approach

Add a standalone script:

- Read alarm rows from the existing SQLite database.
- Select trapped-person and door-block alarms by default.
- Copy the primary alarm image and evidence frames into a validation output directory.
- Generate `manifest.draft.json` with `needs_review: true`, `expected: null`, and `predicted: true`.
- Preserve alarm metadata, detection snapshots, and evidence frame references.

Also update `validation_summary.py` so it skips `needs_review` samples and samples without boolean `expected`/`predicted` values. This prevents draft manifests from being mistaken for labeled validation results.

## Data Flow

`data/elevator.db` -> alarm rows -> image paths under workspace -> copied validation evidence -> `data/validation/<site>/manifest.draft.json`

After human review, the operator changes:

- `needs_review` to `false`
- `expected` to `true` or `false`

Then `scripts/validation_summary.py` can compute recognition metrics from labeled samples only.

## Testing

Use TDD to cover:

- `validation_summary` skips `needs_review` samples.
- The draft builder copies evidence files and produces manifest samples.
- Missing evidence files produce manifest warnings instead of crashing.

## Deferred Work

Do not add a frontend review UI in this pass. A script-generated draft manifest is enough to support the next field-test loop.
