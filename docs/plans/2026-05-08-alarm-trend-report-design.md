# Alarm Trend Report Design

## Goal

Add an operator-facing alarm trend report on the existing `报警记录` page so teams can quickly see recent alarm volume, type mix, status pressure, and the elevators that need the most attention.

## Context

The project already has:

- an alarm list page with status filtering and handling actions,
- `/api/alarms/stats` for coarse totals,
- enough alarm history in SQLite to aggregate by day, type, status, and elevator.

What is missing is a field-usable report view. Operators currently have to scan the raw list to answer questions like:

- 过去 7/30 天报警是在上升还是下降？
- 哪类报警占比最高？
- 哪台电梯最近最频繁告警？
- 当前筛选条件下还有多少待处理积压？

The new audit log page also exposed a smaller usability issue: query filtering only matches raw event payload values, not the action labels users actually see in the UI.

## Selected Design

Use the current `报警记录` route as the reporting surface rather than adding a separate report subsystem.

### Alarm Trend Report

Add a new backend endpoint:

- `GET /api/alarms/trend`

It will return:

- `summary`: total alarms, pending count, resolved/closed count, average daily volume, peak day
- `series`: daily buckets for the requested window
- `by_type`
- `by_status`
- `top_elevators`
- `applied_filters`

Supported filters:

- `days`
- `status`
- `alarm_type`
- optional `elevator_id`

On the frontend, place a compact report panel above the existing alarm table. The page will reuse the same status/type filters for both the report and the list, and add a period selector for `7 / 14 / 30` days.

The visual treatment stays lightweight:

- summary cards for headline metrics,
- horizontal bar rows for daily trend,
- small breakdown panels for type and status,
- a short top-elevator ranking table.

No chart dependency is introduced in this round.

### Audit Search Improvement

Extend audit-log query matching so Chinese action labels such as `系统配置更新` can match the underlying event action code like `config.update`. This keeps the backend behavior aligned with what the UI shows.

## Alternatives Considered

### Add a Dedicated Trend Route

Rejected for now because the existing `报警记录` page is already the natural place where operators inspect alarm history. Keeping report and list together reduces navigation hops.

### Use a Chart Library

Rejected because the current frontend does not use one yet, and the reporting need here is modest. Simple bar rows and tables are sufficient, faster to ship, and easier to maintain.

### Compute Trends Only in Frontend

Rejected because aggregation belongs close to SQLite. Backend aggregation keeps the report consistent, reduces payload size, and avoids duplicating grouping logic in the client.

## Testing

Add backend tests for:

- daily aggregation with mixed status/type data,
- filter behavior,
- top-elevator ranking,
- audit query matching on localized action labels.

Add frontend tests for:

- trend-report normalization/render helpers,
- router/menu exposure if navigation changes,
- audit helper behavior if new label-search helpers are introduced.

Then browser-smoke:

- `http://127.0.0.1:5174/settings?tab=alarm`
- `http://127.0.0.1:5174/audit`
- `http://127.0.0.1:5174/alarms`
