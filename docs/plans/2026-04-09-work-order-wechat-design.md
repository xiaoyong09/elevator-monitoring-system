# Work Order and WeChat Push Design

**Topic:** Generate internal work orders from alarms and notify assigned owners through WeChat Official Account template or subscription messages.

**Date:** 2026-04-09

## Background

The current project already supports:

- alarm creation for trap and door-block events
- alarm persistence in SQLite
- alarm screenshot evidence
- alarm handling and resolve flows in the frontend

However, the system still lacks a closed assignment and notification workflow:

- no internal work-order object
- no assignee model with WeChat `openid`
- no binding between elevators and responsible persons
- no WeChat push service
- no work-order query surface

This makes alarms visible, but not operationally dispatched.

## Goal

Build a minimal but complete workflow:

1. trap or door-block alarm is created
2. the system creates one internal work order
3. the work order is linked to the alarm and elevator
4. the work order resolves the assigned responsible person
5. the system attempts to push a WeChat message to that person
6. push success or failure is recorded on the work order
7. operators can query the work order and its push status in the frontend

## Non-Goals

This round does not include:

- multi-step escalation policies
-抢单 or transfer workflows
- external work-order platform sync
- mini-program processing pages
- complete role-based access control
- group messaging, SMS, or voice call escalation

## Recommended Direction

Use an **internal work-order model plus WeChat Official Account message adapter**.

Why:

- the user explicitly wants the system to generate internal work orders
- work orders should remain usable even if WeChat push fails
- keeping work orders internal preserves traceability and later extensibility

## Core Data Model

### Assignee / Responsible Person

Add a minimal assignee model with fields such as:

- `id`
- `name`
- `phone`
- `wechat_openid`
- `is_active`
- `notes`
- `created_at`
- `updated_at`

This is not a full identity system. Its purpose is to tell the platform who should receive work-order notifications.

### Work Order

Add an internal work-order object with fields such as:

- `id`
- `alarm_id`
- `elevator_id`
- `elevator_name`
- `work_order_type`
- `status`
- `assignee_id`
- `assignee_name`
- `wechat_openid`
- `message_status`
- `message_error`
- `message_id`
- `snapshot_path`
- `notes`
- `created_at`
- `updated_at`
- `resolved_at`

## Relationship Model

Recommended linkage:

- one alarm creates one primary work order
- one work order must reference one alarm
- one elevator may be bound to one responsible person for this round
- work-order records should copy the key assignee snapshot values so that historical records remain understandable even if assignee data changes later

## Elevator-to-Assignee Binding

Use an explicit assignee table and store only `assignee_id` on the elevator model.

This is preferred over duplicating name and `openid` directly onto every elevator because:

- the same person may own multiple elevators
- a changed `openid` should not require editing every elevator manually

## WeChat Push Strategy

Support WeChat Official Account template or subscription messages through an adapter layer.

The business layer should think in terms of "send work-order notification", while the adapter handles:

- access token retrieval
- access token caching and refresh
- message payload assembly
- platform-specific API calls

## Required Configuration

The system should add configuration for at least:

- `wechat_enabled`
- `wechat_app_id`
- `wechat_app_secret`
- `wechat_template_id_trap`
- `wechat_template_id_door_block`
- `wechat_page_path` or equivalent detail-link configuration

## Message Rules

At minimum, the message content should include:

- alarm type
- elevator name
- location
- occurred time
- work-order id
- current work-order status
- whether screenshot evidence is available

## Failure Handling

Push failure must never prevent work-order creation.

Examples:

- no assignee bound
- assignee exists but no `openid`
- access token fetch failed
- WeChat API returned an error

All of these should still leave the work order in the system, with a clear `message_status` and `message_error`.

## Frontend Scope

This round should add:

- assignee management page
- elevator assignee binding control
- work-order list page
- work-order detail visibility
- alarm-to-work-order linkage

It does not need a WeChat-side handling page.

## Acceptance Criteria

This feature is complete only when:

- alarms automatically create work orders
- work orders link to alarms and elevators
- elevators can be assigned to a responsible person
- WeChat push is attempted when `openid` exists
- push success or failure is queryable
- work-order pages show the current dispatch state

## Repository Note

This workspace is not a Git repository, so the design can be saved locally but not committed from this directory.
