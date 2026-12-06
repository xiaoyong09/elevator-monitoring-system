# Validation Workbench Live Summary Refresh Design

## Goal

Make the validation summary cards refresh automatically after review actions, especially bulk review, so the operator does not need to click `刷新统计` manually.

## Context

The workbench already stores review changes in the in-memory manifest rows immediately, but the summary cards still read from the last `summary` payload returned by the backend. That means:

- row status changes look successful,
- but the cards above the table stay stale until the user clicks `刷新统计`.

The backend already exposes `POST /api/validation/manifests/{manifest_name}/summary`, which recalculates the summary from the current manifest payload without saving it first.

## Selected Design

Use the existing summary endpoint as the single source of truth.

After any review-status mutation:

- single-row review change
- bulk confirm
- bulk exclude
- bulk reset to pending

the frontend will enqueue a summary refresh based on the current in-memory manifest.

To keep the UI responsive and avoid overlapping API churn, the refresh path will use a small runner that:

- allows one refresh request in flight at a time,
- coalesces repeated triggers while a refresh is running,
- runs one follow-up refresh if anything changed during the in-flight request.

This preserves backend metric consistency while still feeling immediate to the operator.

## Alternatives Considered

### Recompute Summary Fully In Frontend

Rejected because it duplicates backend business rules such as skipped samples, review-status handling, and warnings. Two implementations would drift.

### Refresh Only Review Counts Locally

Rejected because the summary cards also show totals, rates, and warnings. Partial local updates would make the panel internally inconsistent.

### Save Manifest Before Refreshing Summary

Rejected because summary refresh should remain lightweight and not force persistence for every review click.

## Testing

Add frontend unit tests for the refresh runner:

- a single trigger runs the refresh once,
- overlapping triggers while a request is in flight collapse into one extra run after completion,
- the runner can be reused after completion.

Then browser-smoke that the validation page updates the summary cards immediately after bulk review.
