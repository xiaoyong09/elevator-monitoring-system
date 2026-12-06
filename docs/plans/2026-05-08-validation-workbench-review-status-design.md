# Validation Workbench Review Status Design

## Goal

Add a review state to validation samples so alarm-derived drafts do not enter recognition metrics until an operator confirms them.

This phase focuses on data trust. It does not add media upload, detector replay, or a full evidence package builder.

## Context

The workbench currently supports:

- Manual validation sample editing.
- Generating samples from real alarm records.
- JSON export and Markdown report export.
- Summary metrics from `scripts/validation_summary.py`.

After alarm-derived samples were added, a real field alarm can become a positive sample in one click. That is useful, but it can inflate field metrics before a human confirms the event. A lightweight review state fixes that.

## Selected Design

Add `review_status` to each sample with three values:

- `pending`: sample needs human review and is excluded from metric calculations.
- `confirmed`: sample is accepted and included in metric calculations.
- `excluded`: sample is kept for traceability but excluded from metric calculations.

Defaults:

- Existing samples without `review_status` normalize to `confirmed` for backward compatibility.
- Manual samples created in the UI default to `confirmed`, matching the current workflow where the operator directly labels expected/predicted.
- Alarm-derived samples default to `pending`, because they are drafts created from system events.

## Backend Behavior

`scripts.validation_summary.summarize_manifest` should:

- Count `confirmed`, `pending`, and `excluded` samples in a new `review_counts` object.
- Include only `confirmed` samples in existing metric fields such as `overall.total_samples`, precision, recall, and false-positive rate.
- Add skipped rows for `pending` and `excluded` samples with reasons `review_pending` and `review_excluded`.
- Continue honoring the existing `needs_review` skip behavior for backward compatibility.

`ValidationWorkbenchService` should:

- Preserve and normalize `review_status`.
- Set alarm-derived samples to `pending`.
- Include review status in the Markdown report sample table and summary section.

## Frontend Behavior

The validation workbench should:

- Add a review-status select column to the sample table.
- Show counts for effective samples, pending samples, confirmed samples, and excluded samples in the summary grid.
- Keep the page dense and operational, matching the current Element Plus table/editing style.
- Avoid modal-heavy review workflows in this phase; changing the select and saving the manifest is enough.

## Error Handling

- Unknown `review_status` values normalize to `pending` to avoid accidentally counting untrusted samples.
- Missing `review_status` values normalize to `confirmed` to preserve older manifests.
- Skipped samples remain visible through `summary.skipped_samples` and the Markdown report.

## Testing

Backend:

- Summary skips pending and excluded samples and reports review counts.
- Alarm-derived sample defaults to pending and is skipped from metrics.
- Saved manifests preserve review status.
- Markdown report includes the review-status column and counts.

Frontend:

- Blank samples default to confirmed.
- Normalized alarm-derived samples preserve pending status.
- Summary helpers expose review counts with zero defaults.
- Build verifies the updated table and summary grid compile.

## Non-Goals

- User identity or signature capture.
- Review history/audit log.
- Batch review actions.
- Evidence package ZIP export.
