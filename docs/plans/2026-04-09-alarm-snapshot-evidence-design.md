# Alarm Snapshot Evidence Design

**Topic:** Automatically capture and persist one alarm screenshot for trap and door-block alarms, then expose it in alarm query views.

**Date:** 2026-04-09

## Background

The project already supports:

- monitor-side live snapshot retrieval through the elevator detail view
- alarm record persistence through SQLite
- an `Alarm.images` field in the model
- alarm list and alarm detail views in the frontend

However, the system still lacks an evidence-preservation loop:

- no automatic frame capture when an alarm is created
- no persisted screenshot linked to an alarm record
- no screenshot viewing or downloading in the alarm query UI

This leaves operators dependent on manual snapshot export from elevator detail pages, which is weaker than having alarm-linked evidence.

## Goal

When a trap alarm or door-block alarm is created:

1. attempt to capture exactly one current frame
2. save it to local disk
3. record the relative file path in `Alarm.images`
4. expose it from the backend through a dedicated image endpoint
5. show image availability and viewing/downloading actions in the alarm UI

If screenshot capture fails, the alarm must still be created and the failure reason must be recorded in `Alarm.extra_data`.

## Non-Goals

This round does not include:

- multi-image capture per alarm
- short video clip capture
- binary image storage in SQLite
- watermarking or annotation overlays
- thumbnail generation
- image-specific permission models

## Recommended Direction

Use **file persistence plus relative path references**.

This fits the current architecture because:

- the app already uses local disk for config, logs, and portable packaging
- SQLite should remain focused on business records, not binary blobs
- relative file paths are resilient across development, portable EXE, and installed EXE runtime roots

## Storage Model

Alarm screenshots should be stored on disk under a predictable local evidence tree such as:

```text
logs/alarms/
  2026-04-09/
    elevator-<id>/
      trap_<alarm_id>.jpg
      door_<alarm_id>.jpg
```

The exact naming can be simplified, but it should encode:

- date
- elevator identifier
- alarm identifier or alarm type

## Data Model Rules

### `Alarm.images`

Use this to store relative paths only, for example:

```json
[
  "logs/alarms/2026-04-09/elevator-abc/trap_alarm-123.jpg"
]
```

Do not store absolute file paths.

### `Alarm.extra_data`

Use a consistent object shape to record screenshot capture results.

Success example:

```json
{
  "snapshot_capture": {
    "success": true,
    "saved_at": "2026-04-09T21:30:00"
  }
}
```

Failure example:

```json
{
  "snapshot_capture": {
    "success": false,
    "reason": "latest_frame_unavailable"
  }
}
```

## Backend Flow

### Alarm creation path

When an alarm is about to be created:

1. locate the current monitor by elevator id
2. fetch `latest_frame`
3. if a frame exists, encode it as JPG and save it
4. write the saved relative path into `alarm.images`
5. if any step fails, write a structured failure record into `alarm.extra_data`
6. continue saving the alarm record regardless of snapshot success

### Error-handling principle

Alarm creation must never fail just because snapshot persistence failed.

The alarm itself is the primary record.
The screenshot is evidence enrichment.

## Backend API Surface

Add a dedicated endpoint for alarm-linked images, such as:

- `GET /api/alarms/{alarm_id}/images/{index}`

Its responsibilities:

- resolve the alarm by id
- resolve the requested image path from `Alarm.images`
- map the relative path into the runtime root
- return the image file
- return 404 for missing alarm, missing image index, or missing file

This avoids exposing raw local filesystem paths to the frontend.

## Frontend UX

### Alarm list page

Do not add a large thumbnail column.

Instead:

- show a lightweight evidence action or status
- if an image exists, show `查看截图`
- if capture failed, show `截图失败`
- if there is no evidence info, show `-`

### Alarm detail dialog

Add an "alarm evidence" area that shows:

- image preview when available
- `下载截图` button
- failure reason when capture did not succeed

This keeps the list readable while making the detail view more useful.

## Testing Strategy

### Backend tests

Add coverage for:

- trap alarm creation with successful snapshot persistence
- door-block alarm creation with successful snapshot persistence
- alarm creation when no latest frame exists
- alarm image endpoint success
- alarm image endpoint 404 cases

### Frontend tests

Add or extend tests to cover:

- image action label rendering from alarm data
- failure state rendering when no image exists but capture metadata shows failure

### Manual verification

Recommended manual flow:

1. start a monitor
2. trigger a trap or door-block alarm
3. check the local `logs/alarms` directory
4. open the alarm list
5. open the alarm detail
6. preview and download the image

## Acceptance Criteria

This feature is complete only when:

- an alarm can be created even if snapshot capture fails
- successful captures are saved on disk
- the saved relative path is visible in `Alarm.images`
- the alarm image endpoint serves the file
- the alarm UI shows view/download actions for successful captures
- the alarm UI shows a human-readable failure reason when capture fails

## Repository Note

This workspace is not a Git repository, so the design can be saved locally but not committed from this directory.
