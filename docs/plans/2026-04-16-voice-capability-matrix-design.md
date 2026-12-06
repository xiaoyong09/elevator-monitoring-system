# Voice Capability Matrix Design

## Scope

This design hardens the current voice test flow so field testing can see:

- which camera vendor was inferred
- which delivery path would be required for camera-side talkback
- why the current version can or cannot use that path
- what prerequisites are still missing before real integration

The scope is a diagnostics-first refactor. It does not add a real vendor SDK or
claim that camera-side playback is already supported.

## Problem Summary

- The current backend only distinguishes `adapter_missing` and `vendor_unknown`
  for camera-side delivery.
- The field team cannot tell whether a device should go through a local speaker,
  vendor SDK, or cloud platform path.
- Hikvision, Dahua, and Ezviz have different integration routes and blockers,
  but the current response shape does not model those differences.
- The settings page shows a summary and suggested actions, but not a structured
  capability matrix that explains prerequisites and missing items.

## Approaches Considered

### Option 1: Add real vendor talkback adapters now

This would provide the most direct end-user value, but it is too risky for the
current hardening pass. It requires vendor SDK selection, authentication work,
audio transport details, and device-model validation that we do not yet have.

### Option 2: Add a formal vendor capability matrix and route evaluator

This keeps the existing local TTS behavior, but adds structured diagnostics:

- vendor-specific route strategy
- protocol family
- delivery mode
- adapter key
- prerequisites
- missing requirements
- vendor-specific status and guidance

This is the recommended option because it gives the field team truthful and
actionable guidance without pretending the integration exists.

### Option 3: Keep the current summary and only expand suggested actions

This is too weak. Suggested actions alone do not provide a stable contract for
the frontend and do not help future adapter work.

## Chosen Design

1. Refactor `VoiceService` to define a vendor capability matrix for:
   - Hikvision
   - Dahua
   - Ezviz
2. Split capability evaluation into two layers:
   - vendor inference
   - route evaluation based on vendor, declared audio support, and current
     system support
3. Return a structured capability payload from `describe_delivery_capability`
   with fields such as:
   - `camera_route_strategy`
   - `camera_protocol_family`
   - `camera_delivery_mode`
   - `camera_adapter_key`
   - `camera_required_prerequisites`
   - `camera_missing_requirements`
   - `camera_capability_matrix`
4. Keep the final execution target honest:
   - `local_speaker` when local TTS is available
   - `none` when local TTS is unavailable
5. Update the settings page feedback so the operator can see:
   - which route the selected elevator belongs to
   - whether the device is blocked by missing audio declaration, missing local
     runtime, missing vendor adapter, or cloud-only routing
   - which prerequisites must be checked on site

## Data and Safety Constraints

- Do not add new database fields in this pass.
- Continue inferring vendor from `rtsp_url` and `camera_ip`.
- Do not mark camera delivery as supported when no adapter exists.
- Ezviz should be modeled separately from local-LAN vendors because it often
  requires a cloud platform path even when the device supports talkback.

## Testing Strategy

- Backend:
  - verify Hikvision returns a vendor-specific SDK route payload
  - verify Dahua returns a different adapter key and route payload
  - verify Ezviz returns a cloud-routed blocked status
  - verify declared no-audio devices return explicit missing prerequisites
- Frontend:
  - verify feedback normalization preserves the new matrix fields
  - verify labels and capability card visibility work for vendor-routed payloads
  - verify cloud-routed Ezviz guidance is surfaced clearly
