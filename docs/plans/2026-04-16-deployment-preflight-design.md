# Deployment Preflight Design

## Scope

This design adds a lightweight deployment preflight layer for tomorrow's field
deployment test. The goal is to surface high-probability blocking issues before
the team starts RTSP joint debugging or repeats the same failed smoke runs.

The scope is operational hardening only. It does not add new monitoring or AI
features.

## Problem Summary

- The current project has environment checks and a pilot smoke runner, but it
  still depends on human judgment to notice deployment blockers.
- Some of the most common field returns happen before real camera debugging:
  missing frontend build output, missing operator token, disabled or unavailable
  voice runtime, incomplete WeChat setup, and existing elevators with missing
  RTSP or assignee information.
- The current smoke runner starts mutating data before it tells the operator
  whether the deployment itself is ready.

## Approaches Considered

### Option 1: Only improve the written checklist

This is too weak. Checklists help, but they still rely on manual inspection and
do not reduce repeated returns enough.

### Option 2: Add a backend deployment readiness summary and gate smoke on it

This keeps the current delivery flow, but adds:

- a single API payload with blocking items and warnings
- a non-destructive deployment preflight command
- an early readiness step inside the existing smoke runner

This is the recommended option because it improves deployment confidence with a
small write set and fits the existing field workflow.

### Option 3: Add a full frontend deployment dashboard

This could be useful later, but it is too large for the current field hardening
pass and does not improve tomorrow's deployment enough relative to the cost.

## Chosen Design

1. Add a backend readiness builder that inspects:
   - frontend build availability
   - write protection and operator token state
   - voice runtime availability
   - WeChat configuration completeness
   - required field delivery documents
   - existing elevator configuration risks
2. Expose the result through a new API endpoint:
   - `GET /api/system/deployment-readiness`
3. Return a structured payload with:
   - `overall_status`
   - `blocking_count`
   - `warning_count`
   - `checks`
   - `elevator_summary`
4. Update `scripts/pilot_smoke.py` to:
   - call the readiness endpoint before creating a smoke elevator
   - fail early when blocking items exist
   - preserve readiness details in the smoke report
5. Add a dedicated preflight command for Windows deployment:
   - `deploy/windows/run_preflight_check.bat`

## Safety Constraints

- The preflight command must be non-destructive.
- The readiness endpoint must not attempt to start monitors or modify config.
- Smoke should only fail early on true blocking items, not optional warnings.
- Existing operational flows must remain compatible.

## Testing Strategy

- Backend:
  - verify blocking readiness when frontend output is missing and write access is
    enabled without an operator token
  - verify warning summaries for elevators with missing RTSP, missing assignee,
    missing calibration, or unknown camera routing
- Smoke:
  - verify the runner stops early when readiness reports blocking items
  - verify warning-only readiness records a warning step and continues
- Delivery assets:
  - verify the Windows preflight batch entrypoint exists
