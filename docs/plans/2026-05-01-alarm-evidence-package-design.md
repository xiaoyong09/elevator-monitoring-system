# Alarm Evidence Package Design

## Goal

Improve alarm review quality by attaching a compact evidence package to each trapped-person or door-block alarm. The package should preserve the existing single snapshot behavior while adding enough context for field engineers to understand why the alarm fired.

## Recommended Approach

Use a low-risk evidence package:

- Keep `alarm.images[0]` as the primary snapshot for existing API and UI compatibility.
- Add `alarm.extra_data["detection_snapshot"]` with the latest monitor stats near the alarm trigger.
- Add `alarm.extra_data["evidence_frames"]` with paths to a small set of JPEG frames selected from the monitor frame buffer.
- Add `alarm.extra_data["evidence_capture"]` to report success, frame count, source, and failure reason if capture is unavailable.

## Data Flow

When `ElevatorService._handle_alarm()` or `_handle_door_block()` creates an alarm, it already calls `_attach_alarm_snapshot()`. That method will become the single evidence attachment point:

1. Get the monitor for the alarm elevator.
2. Copy latest detection stats from `monitor.get_latest_stats()`.
3. Save the existing primary snapshot.
4. Ask the monitor for frames near `alarm.occurred_at`.
5. Save up to a small maximum count as JPEG evidence frames.
6. Store all paths and capture metadata in `alarm.extra_data`.

## Compatibility

Existing consumers can keep reading:

- `alarm.images`
- `alarm.extra_data["snapshot_capture"]`

New consumers can read:

- `alarm.extra_data["detection_snapshot"]`
- `alarm.extra_data["evidence_capture"]`
- `alarm.extra_data["evidence_frames"]`

## Testing

Use TDD to cover:

- Alarm creation records a deep-copied detection snapshot.
- Evidence frame paths are saved when buffered frames exist.
- Snapshot-only behavior still works if evidence frames are unavailable.
- Alarm creation survives evidence save failures.

## Deferred Work

Do not introduce MP4/GIF encoding in this pass. JPEG sequences are easier to verify, do not require extra codecs, and are enough for the next field-debugging loop.
