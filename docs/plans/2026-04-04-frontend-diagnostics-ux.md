# Frontend Diagnostics UX Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Make frontend diagnostics, recovery guidance, and alarm-to-device handling consistent enough that operators can quickly identify blocked elevators and follow the next action without guessing.

**Architecture:** Keep the existing Vue 3 + Pinia structure, but add a shared diagnostics view-model layer and small reusable UI surfaces for health status and guidance. Update Dashboard, elevator detail, configuration, and alarms to consume the same monitor health language, while preserving the current backend contracts.

**Tech Stack:** Vue 3, Pinia, Vite, Vitest, Element Plus

---

### Task 1: Build a shared diagnostics view model with tests

**Files:**
- Modify: `frontend/src/utils/monitorDiagnostics.js`
- Create: `frontend/src/utils/monitorDiagnostics.test.js`

**Step 1: Write the failing tests**

```javascript
import { describe, expect, it } from 'vitest'
import { deriveMonitorHealthViewModel } from './monitorDiagnostics'

describe('deriveMonitorHealthViewModel', () => {
  it('marks a connected running monitor as healthy', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-1',
      elevatorName: '1号梯',
      monitorPresent: true,
      isRunning: true,
      isConnected: true,
      latestFrameAvailable: true,
      lastError: '',
      readFailures: 0,
      fps: 12,
      summary: '监控正常',
      suggestedActions: [],
    })

    expect(result.healthLevel).toBe('healthy')
    expect(result.healthTitle).toBe('监控正常')
    expect(result.evidenceReady).toBe(true)
  })

  it('marks a disconnected running monitor as critical', () => {
    const result = deriveMonitorHealthViewModel({
      elevatorId: 'E-2',
      monitorPresent: true,
      isRunning: true,
      isConnected: false,
      latestFrameAvailable: false,
      lastError: 'stream disconnected',
      readFailures: 5,
      fps: 0,
      summary: '无法读取视频流',
      suggestedActions: ['检查 RTSP 地址'],
    })

    expect(result.healthLevel).toBe('critical')
    expect(result.blockingReason).toContain('stream disconnected')
    expect(result.primaryAction.key).toBe('view-diagnostics')
  })
})
```

**Step 2: Run test to verify it fails**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: FAIL because `deriveMonitorHealthViewModel` does not exist yet or does not return the expected shape.

**Step 3: Write the minimal implementation**

Add a pure helper in `frontend/src/utils/monitorDiagnostics.js` that derives:

- `healthLevel`
- `healthTitle`
- `healthSummary`
- `blockingReason`
- `evidenceReady`
- `primaryAction`
- `secondaryActions`

Keep the rules minimal and deterministic:

- healthy when running, connected, frame available, no blocking error
- critical when explicit error, disconnected running stream, or frame path is blocked
- attention for degraded but recoverable states
- unknown when diagnostics are absent

**Step 4: Run test to verify it passes**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: PASS

**Step 5: Commit**

Because this workspace is not a Git repository, skip the commit step and leave a note in the execution log.

### Task 2: Expose the shared health model through the elevator store

**Files:**
- Modify: `frontend/src/stores/elevator.js`
- Test: `frontend/src/utils/monitorDiagnostics.test.js`

**Step 1: Write the failing test**

```javascript
it('stores the derived health view model with normalized diagnostics', async () => {
  const diagnostics = normalizeMonitorDiagnosticsPayload({
    elevator_id: 'E-3',
    monitor_present: true,
    is_running: false,
    is_connected: false,
    latest_frame_available: false,
    summary: '监控未启动',
  })

  const result = deriveMonitorHealthViewModel(diagnostics)

  expect(result.healthLevel).toBe('attention')
  expect(result.primaryAction.key).toBe('start-monitor')
})
```

**Step 2: Run test to verify it fails**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: FAIL until the derived model supports the start-monitor guidance case.

**Step 3: Write the minimal implementation**

Update the derivation logic and elevator store so that:

- fetched diagnostics are normalized once
- derived health information is stored or computed consistently
- pages can call one store method to retrieve the page-ready diagnostics model

Prefer adding a store helper such as `getMonitorHealth(id)` instead of duplicating logic in views.

**Step 4: Run test to verify it passes**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 3: Add reusable health-status UI and wire it into Dashboard

**Files:**
- Create: `frontend/src/components/MonitorHealthCard.vue`
- Create: `frontend/src/components/MonitorActionList.vue`
- Modify: `frontend/src/views/Dashboard.vue`
- Modify: `frontend/src/stores/elevator.js`
- Test: `frontend/src/utils/monitorDiagnostics.test.js`

**Step 1: Write the failing test**

```javascript
it('returns a dashboard-friendly primary action for an unknown monitor state', () => {
  const result = deriveMonitorHealthViewModel(null, {
    defaultAction: 'view-diagnostics',
  })

  expect(result.healthLevel).toBe('unknown')
  expect(result.primaryAction.key).toBe('view-diagnostics')
})
```

**Step 2: Run test to verify it fails**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: FAIL until null or unknown handling is supported.

**Step 3: Write the minimal implementation**

Implement compact shared UI that can render:

- health level tag or badge
- title
- summary
- one primary action
- optional secondary suggestions

Update `Dashboard.vue` so each elevator card:

- shows health state in addition to online or offline
- uses specific summaries after start failures
- replaces generic "检查RTSP地址" copy with diagnostics-driven guidance
- offers quick navigation to detail or config when appropriate

**Step 4: Run test to verify it passes**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: PASS

Then run: `npm test`
Expected: PASS for all frontend tests.

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 4: Turn Elevator Detail into the main diagnostics surface

**Files:**
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/stores/elevator.js`
- Modify: `frontend/src/utils/monitorDiagnostics.js`

**Step 1: Write the failing test**

Add a test in `frontend/src/utils/monitorDiagnostics.test.js`:

```javascript
it('marks snapshot-unavailable diagnostics as critical and evidence not ready', () => {
  const result = deriveMonitorHealthViewModel({
    elevatorId: 'E-4',
    monitorPresent: true,
    isRunning: true,
    isConnected: true,
    latestFrameAvailable: false,
    lastError: '',
    readFailures: 0,
    fps: 0,
    summary: '最新画面不可用',
    suggestedActions: ['刷新诊断'],
  })

  expect(result.healthLevel).toBe('critical')
  expect(result.evidenceReady).toBe(false)
})
```

**Step 2: Run test to verify it fails**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: FAIL until frame-unavailable handling is added.

**Step 3: Write the minimal implementation**

Refactor `ElevatorDetail.vue` so that:

- a unified health card appears in the diagnosis area
- the video placeholder explains why frames are unavailable
- diagnostics actions use consistent labels and placement
- snapshot and export actions consult the derived model instead of ad hoc checks
- current monitor error and current diagnostics do not disagree visually

**Step 4: Run test to verify it passes**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: PASS

Then run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 5: Make Elevator Config a repair-oriented flow

**Files:**
- Modify: `frontend/src/views/ElevatorConfig.vue`
- Modify: `frontend/src/stores/elevator.js`
- Modify: `frontend/src/utils/monitorDiagnostics.js`

**Step 1: Write the failing test**

Add a test in `frontend/src/utils/monitorDiagnostics.test.js`:

```javascript
it('marks calibration-blocked diagnostics with a config-oriented action', () => {
  const result = deriveMonitorHealthViewModel({
    elevatorId: 'E-5',
    monitorPresent: true,
    isRunning: false,
    isConnected: false,
    latestFrameAvailable: false,
    lastError: 'monitor not started',
    readFailures: 0,
    fps: 0,
    summary: '请先启动监控并确认抓拍可用',
    suggestedActions: ['启动监控', '刷新诊断'],
  })

    expect(result.primaryAction.key).toBe('start-monitor')
    expect(result.healthLevel).not.toBe('healthy')
})
```

**Step 2: Run test to verify it fails**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: FAIL until the config-entry case is represented.

**Step 3: Write the minimal implementation**

Update `ElevatorConfig.vue` so that:

- page entry shows repair-relevant status before calibration
- calibration failure context persists on the page
- ROI interactions communicate when the frame is not ready
- operators can move from repair context back to diagnosis context cleanly

Do not expand scope into new backend APIs unless strictly necessary.

**Step 4: Run test to verify it passes**

Run: `npm test -- monitorDiagnostics.test.js`
Expected: PASS

Then run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 6: Close the alarm-to-device handling loop

**Files:**
- Modify: `frontend/src/views/AlarmList.vue`
- Modify: `frontend/src/stores/alarm.js`

**Step 1: Write the failing test**

Write a small unit-level helper test if a new helper is introduced; otherwise note that this task is verified through page behavior.

Minimum expected behavior:

- each alarm can route to the corresponding elevator detail page
- handling flow supports handler and note data instead of silently leaving fields blank

**Step 2: Run test to verify it fails**

Run: `npm test`
Expected: Either a targeted unit test fails or the behavior is absent in manual verification.

**Step 3: Write the minimal implementation**

Update `AlarmList.vue` so that:

- each row includes a quick path to the elevator detail page
- action flows can pass handler and note inputs
- the detail dialog reflects the new closure flow clearly

Keep the workflow light. This is not a full work-order system.

**Step 4: Run test to verify it passes**

Run: `npm test`
Expected: PASS

**Step 5: Commit**

Skip commit because Git is unavailable here.

### Task 7: Refresh documentation and verify the operator journey

**Files:**
- Modify: `docs/plans/2026-04-04-frontend-diagnostics-ux-design.md`
- Optionally modify: `tests/frontend/manual_api_alignment.md`

**Step 1: Write the failing check**

List the operator scenarios that must now be demonstrably better:

- startup failure
- snapshot failure
- calibration failure
- alarm to device navigation

If the manual alignment note does not cover them, treat that gap as the failing condition.

**Step 2: Run check to verify it fails**

Review the existing manual note.
Expected: It does not yet document the upgraded operator journey.

**Step 3: Write the minimal implementation**

Update the supporting note or design doc appendix with concrete manual verification steps for the upgraded UX.

**Step 4: Run check to verify it passes**

Review the updated note and confirm the four key scenarios are covered.

**Step 5: Commit**

Skip commit because Git is unavailable here.
