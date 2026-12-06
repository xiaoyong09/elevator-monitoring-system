# Monitor Visibility Recovery Design

## Scope

This design hardens the monitor watch flows that currently require a manual
"refresh diagnostics" action after the workstation sleeps, the browser tab
returns to the foreground, or the preview stream gets stuck on an old frame.

The target is a small, low-risk refactor across the detail page, dashboard, and
media API responses. It does not replace the existing preview transport or add
a new player stack.

## Problem Summary

- The detail page only performs a one-shot refresh on `visibilitychange`.
- The detail page preview image has no dedicated self-healing path when the
  `preview.mjpg` request hangs or errors after resume.
- The dashboard refreshes snapshot URLs on polling, but it does not treat
  resume/focus as first-class recovery events.
- Snapshot and preview responses do not explicitly disable caching, which leaves
  browsers and proxies free to reuse old media responses during resume.

## Approaches Considered

### Option 1: Replace the preview transport with a richer player

This could move the system toward HLS, MSE, or a full RTSP-to-browser bridge.
It might improve recovery long-term, but it is too large for the current field
hardening pass and would create too much integration risk.

### Option 2: Add a lightweight recovery coordinator on top of the current flow

This keeps the existing MJPEG preview and snapshot polling, but adds:

- deduped recovery calls
- resume/focus/pageshow recovery hooks
- preview retry on image error
- explicit no-store headers on media endpoints

This is the recommended option because it directly addresses the current field
failures with a small write set and clear regression coverage.

### Option 3: Fix only backend caching

This is too weak. No-store headers are important, but they do not reconnect the
detail page preview or the realtime websocket after resume.

## Chosen Design

1. Add a small frontend utility for monitor recovery decisions:
   - dedupe overlapping recovery requests
   - decide when a recovered diagnostics payload should force a preview refresh
2. Update `ElevatorDetail.vue` to:
   - recover on `visibilitychange`, `focus`, and `pageshow`
   - retry preview on image error
   - reconnect the websocket after unexpected close while monitoring
   - bump the preview token when diagnostics recover usable frames
3. Update `Dashboard.vue` to:
   - treat `visibilitychange`, `focus`, and `pageshow` as dashboard recovery events
   - route resume events through the existing deduped poller
4. Update backend media endpoints to send explicit anti-cache headers for:
   - `/api/elevators/{id}/snapshot`
   - `/api/elevators/{id}/preview.mjpg`

## Safety Constraints

- No new global monitor lifecycle state is introduced.
- Recovery requests must be deduped to avoid piling up API calls after resume.
- Preview refresh remains gated by monitoring state and diagnostics readiness.
- The backend change is response-header only and should not alter stream bytes.

## Testing Strategy

- Backend:
  - verify snapshot responses disable caching
  - verify preview responses disable caching
- Frontend:
  - test recovery helper rules for preview refresh decisions
  - test recovery helper deduplication
  - keep existing dashboard polling tests green

