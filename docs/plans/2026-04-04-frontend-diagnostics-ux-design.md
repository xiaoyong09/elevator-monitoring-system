# Frontend Diagnostics UX Design

**Topic:** Frontend diagnostics, error recovery, and operator guidance improvements

**Date:** 2026-04-04

## Background

The current elevator monitoring project already contains useful diagnostics capabilities:

- monitor diagnostics API responses
- normalized diagnostics helpers in the frontend
- snapshot download and field-evidence export actions
- calibration and monitoring error messages

However, these capabilities are scattered across individual pages. The operator experience is still fragmented:

- Dashboard only shows coarse online or offline state and gives generic failure messages
- Elevator detail shows richer diagnostics, but not as the primary decision surface
- Configuration flow assumes the operator already understands current monitor health
- Alarm handling is not tightly connected to the monitor diagnosis and recovery flow

This design focuses on upgrading the frontend experience without expanding backend algorithms or introducing a new delivery scope.

## Goals

This round should let an on-site operator answer three questions in 10 to 20 seconds:

1. Is this elevator healthy, at risk, or blocked by a fault?
2. Is the problem in startup, stream connection, frame capture, calibration, or alarm handling?
3. What should the operator do next?

## Non-Goals

This round does not include:

- authentication or audit capabilities
- new backend monitoring algorithms
- changes to RTSP core processing logic
- service deployment changes
- a full workflow wizard or ticketing system

## Recommended Direction

Use a diagnostics-center approach:

- keep existing backend interfaces and diagnostics payloads
- unify frontend interpretation of monitor health
- surface the same health language across Dashboard, elevator detail, configuration, and alarms
- make error states persistent on the page instead of relying on transient toast messages

This gives a visible operator-experience improvement without turning the project into a large redesign.

## Scope

The main pages in scope are:

- `frontend/src/views/Dashboard.vue`
- `frontend/src/views/ElevatorDetail.vue`
- `frontend/src/views/ElevatorConfig.vue`
- `frontend/src/views/AlarmList.vue`

The main frontend support layers in scope are:

- `frontend/src/stores/elevator.js`
- `frontend/src/stores/alarm.js`
- `frontend/src/utils/monitorDiagnostics.js`
- new shared UI components for health cards and action hints if they reduce duplication

## Unified Monitor Health Model

All diagnostics-related UI should derive from one shared frontend health model.

### Health Levels

#### `healthy`

Use when monitoring is running, video is connected, a recent frame is available, and there is no blocking error.

UI intent:

- green tone
- confirmatory copy such as "监控正常"
- primary action can remain operational, for example refresh or view detail

#### `attention`

Use when the operator can still continue, but there is risk or degraded confidence. Example cases:

- monitor not started yet
- low or unstable FPS
- recent frame temporarily unavailable
- read failures increasing

UI intent:

- yellow tone
- warning copy such as "建议检查视频流状态"
- point the operator to the next check without implying total failure

#### `critical`

Use when a key step is blocked. Example cases:

- monitor start failed
- stream is not connected
- snapshot cannot be retrieved
- calibration failed
- diagnostics include a clear blocking `last_error`

UI intent:

- red tone
- action-oriented copy such as "当前无法获取有效画面"
- show suggested actions prominently

#### `unknown`

Use when no diagnostics have been fetched yet or the page is still waiting for the first usable result.

UI intent:

- gray tone
- avoid presenting unknown as healthy

## Page Responsibilities

### Dashboard

Dashboard is the triage surface.

It should:

- show each elevator's health level, summary, and most relevant next action
- distinguish between "offline", "not started", and "startup failed"
- make it obvious which elevator needs attention first
- route the operator into detail or config when needed

It should not:

- carry the full diagnosis history
- overload the card with every metric

### Elevator Detail

Elevator detail is the diagnosis surface.

It should:

- present a unified health card above or near the video area
- explain current failure reason and suggestions
- make refresh, retry, copy summary, export JSON, and snapshot download easy to find
- use graceful placeholder states when live frames are unavailable

It should be the main place an operator lands after a failure.

### Elevator Config

Configuration is the repair surface.

It should:

- make prerequisites explicit before ROI editing or calibration
- explain why calibration is blocked or failed
- preserve repair-relevant failures on the page
- reduce guesswork around whether the operator can safely proceed

It should not try to replace the full diagnosis page.

### Alarm List

Alarm list is the handling and closure surface.

It should:

- help the operator move from an alarm to the corresponding elevator diagnosis page
- support lightweight handling notes and clearer closure flow
- keep alarm resolution tied to the actual device context

## Key Interaction Flows

### 1. Start or recover monitoring from Dashboard

After clicking start:

- the card enters a clear pending state
- the frontend refreshes diagnostics immediately after the request finishes
- the next state is derived from diagnostics, not a generic success or failure toast

Possible outcomes:

- healthy: monitoring started and frame path is available
- attention: monitoring started but frame readiness is still incomplete
- critical: startup failed or the stream remains unavailable

### 2. Diagnose from Elevator Detail

The page should make the current monitor condition readable at a glance.

If video cannot be shown, the placeholder should explain why:

- monitor not started
- stream not connected
- latest frame unavailable
- snapshot cannot be fetched

The operator should always have direct access to:

- refresh diagnostics
- retry start or stop
- copy summary
- export evidence
- download snapshot when possible

### 3. Repair from Elevator Config

Calibration and ROI editing should reflect live prerequisites instead of assuming the stream is ready.

If the frame is unavailable:

- calibration should show a blocking reason
- ROI drawing should explain it is waiting for a valid image
- page messaging should direct the operator to the relevant recovery path

### 4. Close the loop from Alarm List

Each alarm should offer a clear path to the related elevator detail page.

Handling and resolve actions should encourage:

- a handler identity
- a short note
- a quick return to the diagnosis surface when the operator needs current monitor context

## State Management Strategy

The existing elevator store remains the source of raw monitor data.

The main architectural change is to add a shared "view model" layer in `frontend/src/utils/monitorDiagnostics.js` that derives page-ready fields such as:

- `healthLevel`
- `healthTitle`
- `healthSummary`
- `primaryAction`
- `secondaryActions`
- `blockingReason`
- `evidenceReady`

This keeps health interpretation consistent across pages and reduces repeated branching in page components.

## Error Messaging Rules

Error display should be based on operational impact rather than endpoint names.

### `info`

Use for non-blocking hints or unknown state.

### `warning`

Use when the operator may continue but the result is unreliable or incomplete.

### `error`

Use when the operator cannot safely continue the current action without intervention.

Toast messages should only acknowledge that an event just happened. Persistent page sections should explain what is still wrong now.

## Refresh Strategy

Diagnostics refresh behavior should be predictable:

- Dashboard: refresh diagnostics after start or stop actions and for visible recovery actions
- Elevator detail: refresh on page entry, after start or stop, after snapshot failure, and after calibration-related failures
- Elevator config: refresh on page entry and after calibration attempts

This keeps the UI responsive without turning every page into a high-frequency polling surface.

## Validation Strategy

### Unit-Level Validation

Add frontend tests for diagnostics normalization and health-model derivation. Cover at least:

- healthy stream
- not started
- started but disconnected
- snapshot unavailable
- startup failure
- calibration failure

### Page-Level Validation

Verify these core flows:

- Dashboard start failure shows actionable summary and path to detail
- Elevator detail retains snapshot failure context and suggestions
- Elevator config preserves calibration failure reason
- Alarm list links back to the corresponding elevator detail view

### Operator Acceptance Criteria

This round is considered successful when:

- operators can identify the most urgent elevator from Dashboard without opening every detail page
- action failures leave persistent, readable recovery context on the page
- all major failure states expose at least one clear next step
- alarm handling can route directly into the related diagnosis surface
- copied and exported diagnostics remain aligned with what the operator sees on screen

## Delivery Notes

The current workspace is not a Git repository, so the design can be saved locally but cannot be committed from this directory.
