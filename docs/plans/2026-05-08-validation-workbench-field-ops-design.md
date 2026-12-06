# Validation Workbench Field Ops Design

## Goal

Complete the next three field-workflow upgrades for the validation workbench:

1. Include raw evidence files inside the acceptance package ZIP.
2. Add sample filtering and bulk review actions in the workbench.
3. Autofill the reviewer from the current operator context.

The implementation should stay compatible with the current file-backed manifest and token-based write protection.

## Context

The current workbench already supports:

- Manual and alarm-derived validation samples.
- Evidence preview from linked alarm images.
- Acceptance package export with report, manifest JSON, and evidence index.
- Reviewer and reviewed-at audit fields stored in the manifest.

The current system does not have true user accounts. The only write protection is the shared operator token configured in Settings. That means "current user" must be implemented as a local operator profile rather than a server-authenticated identity.

## Selected Design

### 1. Acceptance Package Includes Evidence Files

Extend the ZIP export so it includes referenced evidence files when they exist on disk.

Package structure:

- `<manifest>-validation-report.md`
- `<manifest>-validation-export.json`
- `<manifest>-evidence-index.md`
- `<manifest>-evidence-index.json`
- `evidence/...` for copied raw files

Rules:

- Collect unique file candidates from each sample's `evidence_images`.
- Also consider `source` when it points to a local file path and is not already covered.
- Resolve relative paths against the runtime root so existing alarm evidence like `evidence/alarm-1.jpg` can be found reliably.
- Skip missing files instead of failing the export.
- Add package metadata to the evidence index so field teams can see which files were bundled and which references were missing.

This keeps the export reliable in mixed field data while making the ZIP self-contained when files are present.

### 2. Filtering And Bulk Review

Add a lightweight operator toolbar above the sample table.

Filters:

- Review status
- Alarm type
- Text keyword across sample id, alarm id, source, reviewer, and notes

Bulk actions:

- Confirm selected
- Exclude selected
- Reset selected to pending
- Clear selection

Behavior:

- Use Element Plus table selection.
- Bulk status changes reuse the same review-audit rules as single-row edits.
- Bulk actions operate only on the currently selected rows, not on the filtered result set implicitly.
- The table body should render the filtered rows only, while summary cards continue to reflect the full manifest summary.

This keeps the UI predictable and avoids hidden mass changes.

### 3. Reviewer Autofill From Current Operator

Because the app has no account login, introduce a local "current operator" profile stored in browser localStorage.

UI:

- Add a `当前操作人` field in Settings next to the operator token.
- Persist it locally per browser, just like the operator token.

Workbench behavior:

- On load, if `manifest.reviewer` is blank, prefill it from the current operator name.
- New review actions use the current operator as the default reviewer.
- Existing explicit sample reviewer values are preserved.

This provides the user-facing outcome we want now, while staying honest about the current auth model.

## Alternatives Considered

### Hard-Fail ZIP Export When Any Evidence File Is Missing

Rejected because field packages often include partial evidence. Failing the whole export would block delivery when one referenced image is gone.

### Filtered Bulk Actions Implicitly Affect All Visible Rows

Rejected because it is too easy to change many rows accidentally. Explicit selection is safer.

### Add Backend User Accounts

Rejected for this batch because it would expand into identity, sessions, migrations, and permissions. A local operator profile is enough for the current workflow.

## Testing

Backend tests:

- Acceptance package ZIP contains copied evidence files under `evidence/`.
- Missing evidence references do not fail export and are marked in the evidence index.

Frontend unit tests:

- Helper filters samples by status, type, and keyword.
- Helper applies bulk review audit correctly.
- Operator-profile storage reads and writes correctly.

Browser smoke:

- Settings saves current operator locally.
- Validation page autofills reviewer from current operator.
- Filter toolbar narrows rows.
- Bulk review updates selected rows.
- Acceptance package button still works and UI stays clean.

## Non-Goals

- True multi-user authentication
- Server-side user sessions
- Immutable review history
- Bulk editing fields other than review status
