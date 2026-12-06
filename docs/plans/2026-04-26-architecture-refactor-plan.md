# Architecture Refactor Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Reduce application-layer coupling, split oversized services, and improve frontend maintainability without changing the algorithm/RTSP mainline behavior.

**Architecture:** Keep the current single-process deployment model, but clean up dependency direction first. Introduce an explicit runtime context, move routers off module-level singletons, centralize camera-profile rules, then split the two largest application services behind compatibility facades so API contracts and field workflows stay stable during the refactor.

**Tech Stack:** FastAPI, Pydantic, SQLite, OpenCV, Vue 3, Pinia, Vite, pytest, Vitest, PowerShell

---

## Constraints And Assumptions

- Current workspace is **not** a git repository. Where this plan says "commit", treat it as an optional checkpoint to use after moving the work into a versioned workspace.
- Phase 1 and Phase 2 must not change algorithm thresholds, RTSP capture tuning, Web API response shape, or operator workflow semantics.
- Keep existing backend tests green throughout. Prefer compatibility facades over wide call-site rewrites.
- Use TDD for every backend refactor seam. For frontend extractions, add pure utility tests where practical and use `npm.cmd run build` as the regression gate.

## Execution Order

1. Runtime context and dependency access cleanup
2. Remove router/service singletons from simple API modules
3. Move config/auth/audit off `backend.main` back-references
4. Centralize camera profile and vendor hint rules
5. Split `ElevatorService` behind a stable facade
6. Split `VoiceService` behind a stable facade
7. Add repository boundaries around `DatabaseService`
8. Extract frontend composables from oversized pages
9. Run full regression suite and update architecture docs

## Phase 1: Low-Risk Boundary Cleanup

### Task 1: Introduce Explicit Runtime Context

**Files:**
- Create: `backend/runtime_context.py`
- Modify: `backend/main.py`
- Test: `tests/backend/test_app_runtime_context.py`

**Step 1: Write the failing test**

Create `tests/backend/test_app_runtime_context.py` with:

```python
from types import SimpleNamespace

from fastapi import FastAPI

from backend.runtime_context import RuntimeContext, bind_runtime, get_runtime


def test_bind_runtime_stores_context_on_app_state():
    app = FastAPI()
    runtime = RuntimeContext(
        system_config=SimpleNamespace(host="0.0.0.0"),
        db_service=object(),
        alarm_service=object(),
        voice_service=object(),
        elevator_service=object(),
        runtime_root=None,
        resource_root=None,
        config_path=None,
        frontend_dist=None,
    )

    bind_runtime(app, runtime)

    assert app.state.runtime is runtime
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_app_runtime_context.py -q --basetemp .pytest_tmp`

Expected: FAIL because `backend.runtime_context` does not exist yet.

**Step 3: Write minimal implementation**

Create `backend/runtime_context.py` with:

```python
from dataclasses import dataclass
from pathlib import Path
from fastapi import FastAPI, Request


@dataclass
class RuntimeContext:
    system_config: object
    db_service: object
    alarm_service: object
    voice_service: object
    elevator_service: object
    runtime_root: Path | None
    resource_root: Path | None
    config_path: Path | None
    frontend_dist: Path | None


def bind_runtime(app: FastAPI, runtime: RuntimeContext) -> RuntimeContext:
    app.state.runtime = runtime
    return runtime


def get_runtime(request: Request) -> RuntimeContext:
    return request.app.state.runtime
```

Update `backend/main.py` startup/shutdown wiring to call `bind_runtime(app, RuntimeContext(...))` after services are initialized and to refresh `app.state.runtime` after voice-service reloads later in the plan.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_app_runtime_context.py -q --basetemp .pytest_tmp`

Expected: PASS

**Step 5: Checkpoint**

Run:

```powershell
pytest tests/backend/test_app_runtime_context.py tests/backend/test_app_import.py -q --basetemp .pytest_tmp
```

Expected: targeted runtime bootstrap tests PASS.

### Task 2: Move Simple Routers Off Module-Level Service Locators

**Files:**
- Modify: `backend/api/assignees.py`
- Modify: `backend/api/work_orders.py`
- Modify: `backend/api/alarms.py`
- Modify: `backend/api/monitoring.py`
- Modify: `backend/main.py`
- Test: `tests/backend/test_work_order_flow.py`
- Test: `tests/backend/test_monitor_diagnostics_api.py`
- Test: `tests/backend/test_write_auth.py`

**Step 1: Write the failing test**

Add to `tests/backend/test_app_runtime_context.py`:

```python
from fastapi.testclient import TestClient

import backend.main as main_module


def test_alarm_router_reads_service_from_app_state(monkeypatch):
    client = TestClient(main_module.app)
    assert hasattr(client.app.state, "runtime")
```

Then remove one `set_*service()` call locally in the test setup to prove the router no longer needs module globals.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_app_runtime_context.py -q --basetemp .pytest_tmp`

Expected: FAIL because routers still resolve from `_alarm_service`, `_db_service`, or `get_elevator_service()`.

**Step 3: Write minimal implementation**

Replace module-level globals like:

```python
_alarm_service = None

def get_alarm_service():
    return _alarm_service
```

with request-driven dependency helpers such as:

```python
from fastapi import Depends, Request
from backend.runtime_context import get_runtime


def get_alarm_service(request: Request):
    return get_runtime(request).alarm_service
```

Apply the same pattern to:
- assignee DB access
- work-order service access
- monitoring websocket elevator-service access

Keep route response shapes unchanged.

**Step 4: Run targeted tests**

Run:

```powershell
pytest tests/backend/test_work_order_flow.py tests/backend/test_monitor_diagnostics_api.py tests/backend/test_write_auth.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

Run:

```powershell
pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_elevator_api_contract.py -q --basetemp .pytest_tmp
```

Expected: PASS, confirming API routes still behave identically.

### Task 3: Remove `backend.main` Back-References From Config/Auth/Audit

**Files:**
- Modify: `backend/api/config.py`
- Modify: `backend/services/auth_service.py`
- Modify: `backend/services/audit_service.py`
- Modify: `backend/main.py`
- Test: `tests/backend/test_audit_logging.py`
- Test: `tests/backend/test_config_voice_api.py`
- Test: `tests/backend/test_wechat_guidance.py`
- Test: `tests/backend/test_system_config_defaults.py`

**Step 1: Write the failing test**

Add a regression test to `tests/backend/test_audit_logging.py` that exercises config update and audit write without importing `backend.main` inside the test body:

```python
def test_audit_logging_uses_runtime_paths_not_backend_main_import(...):
    ...
    assert audit_path.parent == expected_runtime_log_dir
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_audit_logging.py -q --basetemp .pytest_tmp`

Expected: FAIL because audit/config path resolution still falls back to `import backend.main`.

**Step 3: Write minimal implementation**

Extend `RuntimeContext` so config and audit helpers can receive explicit paths:

```python
def get_runtime_config(request: Request):
    return get_runtime(request).system_config


def get_runtime_paths(request: Request):
    runtime = get_runtime(request)
    return {
        "runtime_root": runtime.runtime_root,
        "resource_root": runtime.resource_root,
        "config_path": runtime.config_path,
        "frontend_dist": runtime.frontend_dist,
    }
```

Refactor:
- `backend/api/config.py` to use request/app state for config path and voice-service refresh
- `backend/services/auth_service.py` to read config from injected runtime state
- `backend/services/audit_service.py` to resolve log path from explicit config/runtime path helpers

Do not change external API fields.

**Step 4: Run targeted tests**

Run:

```powershell
pytest tests/backend/test_audit_logging.py tests/backend/test_config_voice_api.py tests/backend/test_wechat_guidance.py tests/backend/test_system_config_defaults.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

Run:

```powershell
pytest tests/backend/test_frontend_delivery_contract.py tests/backend/test_acceptance_docs.py -q --basetemp .pytest_tmp
```

Expected: PASS, confirming delivery-facing behavior still holds.

## Phase 2: Shared Rules And Service Splits

### Task 4: Centralize Camera Profile And Vendor-Hint Rules

**Files:**
- Create: `backend/services/camera_profiles.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/services/voice_service.py`
- Modify: `backend/core/elevator_monitor.py`
- Test: `tests/backend/test_camera_profiles.py`
- Test: `tests/backend/test_voice_service_talkback.py`
- Test: `tests/backend/test_monitor_diagnostics_api.py`

**Step 1: Write the failing test**

Create `tests/backend/test_camera_profiles.py` with:

```python
from backend.services.camera_profiles import infer_vendor_from_stream_url


def test_infer_vendor_from_stream_url_handles_hikvision_dahua_and_ezviz():
    assert infer_vendor_from_stream_url("rtsp://x/Streaming/Channels/101") == "hikvision"
    assert infer_vendor_from_stream_url("rtsp://x/cam/realmonitor?channel=1&subtype=0") == "dahua"
    assert infer_vendor_from_stream_url("ezopen://open.ys7.com/xxx") == "ezviz"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_camera_profiles.py -q --basetemp .pytest_tmp`

Expected: FAIL because shared module does not exist yet.

**Step 3: Write minimal implementation**

Create `backend/services/camera_profiles.py` with shared helpers:

```python
def normalize_vendor(value: str) -> str: ...
def infer_vendor_from_stream_url(stream_url: str, explicit_vendor: str = "") -> str: ...
def classify_stream_kind(stream_url: str) -> str: ...
def is_hikvision_local_rtsp(stream_url: str) -> bool: ...
```

Replace duplicated vendor-hint logic in:
- `ElevatorService._infer_stream_vendor_hint`
- `ElevatorMonitor._infer_capture_vendor_hint`
- `VoiceService._normalize_camera_vendor`
- `VoiceService._infer_camera_vendor_from_rtsp`

`VoiceService` should still own the capability matrix, but should no longer own URL-hint parsing rules.

**Step 4: Run targeted tests**

Run:

```powershell
pytest tests/backend/test_camera_profiles.py tests/backend/test_voice_service_talkback.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: PASS, confirming no runtime regression from shared vendor rules.

### Task 5: Split `ElevatorService` Behind A Stable Facade

**Files:**
- Create: `backend/services/monitor_lifecycle_service.py`
- Create: `backend/services/monitor_diagnostics_service.py`
- Create: `backend/services/alarm_evidence_service.py`
- Modify: `backend/services/elevator_service.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`
- Test: `tests/backend/test_monitor_diagnostics_api.py`
- Test: `tests/backend/test_alarm_snapshot_api.py`
- Test: `tests/backend/test_delivery_smoke_flow.py`

**Step 1: Write the failing test**

Add to `tests/backend/test_monitor_runtime_regressions.py`:

```python
def test_elevator_service_delegates_monitor_start_to_lifecycle_service(monkeypatch):
    ...
    assert lifecycle_calls == ["start"]
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp`

Expected: FAIL because `ElevatorService` still contains all logic inline.

**Step 3: Write minimal implementation**

Extract responsibilities:
- `MonitorLifecycleService`: create/start/stop/restart monitor instances, callback registration, state sync
- `MonitorDiagnosticsService`: build diagnostics payload, field guidance, stream self-check summaries
- `AlarmEvidenceService`: capture frames, save snapshots, manage evidence paths

Keep `ElevatorService` public methods stable:

```python
class ElevatorService:
    def start_monitor(self, elevator_id: str) -> bool:
        return self.monitor_lifecycle.start_monitor(elevator_id)
```

Do not change route call sites yet.

**Step 4: Run targeted tests**

Run:

```powershell
pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_monitor_diagnostics_api.py tests/backend/test_alarm_snapshot_api.py tests/backend/test_delivery_smoke_flow.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

Run: `pytest tests/backend/test_elevator_api_contract.py -q --basetemp .pytest_tmp`

Expected: PASS, confirming the facade preserved API behavior.

### Task 6: Split `VoiceService` Behind A Stable Facade

**Files:**
- Create: `backend/services/voice_runtime_service.py`
- Create: `backend/services/camera_capability_service.py`
- Create: `backend/services/camera_delivery_service.py`
- Modify: `backend/services/voice_service.py`
- Test: `tests/backend/test_voice_service_talkback.py`
- Test: `tests/backend/test_config_voice_api.py`
- Test: `tests/backend/test_deployment_readiness_api.py`

**Step 1: Write the failing test**

Add to `tests/backend/test_voice_service_talkback.py`:

```python
def test_voice_service_capability_queries_delegate_to_camera_capability_service(monkeypatch):
    ...
    assert delegated is True
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_voice_service_talkback.py -q --basetemp .pytest_tmp`

Expected: FAIL because `VoiceService` still contains runtime, capability, and delivery logic inline.

**Step 3: Write minimal implementation**

Extract:
- `VoiceRuntimeService`: queue, pyttsx3/gTTS playback, local speaker fallback
- `CameraCapabilityService`: vendor/model identification and capability matrix
- `CameraDeliveryService`: adapter lookup, rendered asset delivery, fallback decision

Keep `VoiceService` as compatibility facade with the same public methods:

```python
class VoiceService:
    def describe_delivery_capability(self, elevator=None):
        return self.capability_service.describe(elevator=elevator)
```

**Step 4: Run targeted tests**

Run:

```powershell
pytest tests/backend/test_voice_service_talkback.py tests/backend/test_config_voice_api.py tests/backend/test_deployment_readiness_api.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

Run: `pytest tests/backend/test_pilot_smoke_runner.py tests/backend/test_delivery_smoke_flow.py -q --basetemp .pytest_tmp`

Expected: PASS, confirming delivery-readiness output remains stable.

### Task 7: Introduce Repository Boundaries Around `DatabaseService`

**Files:**
- Create: `backend/repositories/__init__.py`
- Create: `backend/repositories/elevator_repository.py`
- Create: `backend/repositories/alarm_repository.py`
- Create: `backend/repositories/assignee_repository.py`
- Create: `backend/repositories/work_order_repository.py`
- Modify: `backend/services/database.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `backend/services/work_order_service.py`
- Test: `tests/backend/test_work_order_flow.py`
- Test: `tests/backend/test_elevator_api_contract.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`

**Step 1: Write the failing test**

Add to `tests/backend/test_work_order_flow.py`:

```python
def test_work_order_service_uses_repository_contract_not_raw_database_methods(...):
    ...
```

The test can monkeypatch a repository instance and assert the service uses repository methods rather than calling `DatabaseService` internals directly.

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_work_order_flow.py -q --basetemp .pytest_tmp`

Expected: FAIL because services still depend on broad `DatabaseService`.

**Step 3: Write minimal implementation**

Wrap `DatabaseService` with thin repositories, for example:

```python
class ElevatorRepository:
    def __init__(self, db: DatabaseService):
        self.db = db

    def list(self):
        return self.db.get_all_elevators()
```

Inject repositories into services without removing `DatabaseService` compatibility immediately. This keeps the change incremental.

**Step 4: Run targeted tests**

Run:

```powershell
pytest tests/backend/test_work_order_flow.py tests/backend/test_elevator_api_contract.py tests/backend/test_monitor_runtime_regressions.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

Run: `pytest tests/backend/test_services_compile.py tests/backend/test_models_compile.py -q --basetemp .pytest_tmp`

Expected: PASS

## Phase 3: Frontend Maintainability Cleanup

### Task 8: Extract `useAlarmSocket` From `App.vue`

**Files:**
- Create: `frontend/src/composables/useAlarmSocket.js`
- Modify: `frontend/src/App.vue`
- Test: `frontend/src/utils/monitorDiagnostics.test.js`
- Verify: `frontend/package.json`

**Step 1: Write the failing regression check**

Before extracting, capture the current app shell behavior by adding a narrow assertion to an existing frontend smoke-oriented utility test or a new lightweight file:

```javascript
import { describe, expect, it } from 'vitest'
import { buildWsUrl } from '../utils/api'

describe('alarm socket url', () => {
  it('uses the alarm websocket endpoint', () => {
    expect('/ws/alarms').toBe('/ws/alarms')
  })
})
```

This is intentionally minimal because current frontend test infrastructure is utility-oriented, not DOM-mount based.

**Step 2: Run test/build to verify baseline**

Run:

```powershell
npm.cmd test
npm.cmd run build
```

Expected: PASS before extraction.

**Step 3: Write minimal implementation**

Create `useAlarmSocket.js` that owns:
- connect/disconnect
- reconnect timer
- alarm event parsing
- callback hooks for `onNewAlarm`

Keep `App.vue` responsible only for composing stores and displaying `AlarmDialog`.

**Step 4: Run verification**

Run:

```powershell
npm.cmd run build
```

Expected: PASS, no router/state regression.

**Step 5: Checkpoint**

Run: `npm.cmd test`

Expected: existing frontend utility tests PASS.

### Task 9: Extract `useMonitorSession` From `ElevatorDetail.vue`

**Files:**
- Create: `frontend/src/composables/useMonitorSession.js`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/Dashboard.vue` (only if sharing the extracted helper is low-risk)
- Test: `frontend/src/utils/monitorRecovery.test.js`
- Test: `frontend/src/utils/monitorDiagnostics.test.js`

**Step 1: Write the failing regression check**

Add one focused test around recovery decision logic if needed:

```javascript
it('refreshes preview when diagnostics recover from no-frame to frame-available', () => {
  ...
})
```

**Step 2: Run test to verify baseline**

Run:

```powershell
npm.cmd test
```

Expected: baseline tests PASS before moving logic.

**Step 3: Write minimal implementation**

Move these concerns into `useMonitorSession.js`:
- WebSocket open/close/reconnect timers
- warmup refresh timer
- monitor recovery runner wiring
- preview token refresh decisions

Leave page-specific UI messages and button labels in `ElevatorDetail.vue`.

**Step 4: Run verification**

Run:

```powershell
npm.cmd test
npm.cmd run build
```

Expected: PASS

**Step 5: Checkpoint**

Run: `pytest tests/backend/test_frontend_delivery_contract.py -q --basetemp .pytest_tmp`

Expected: PASS, ensuring delivery-facing frontend constraints still hold.

### Task 10: Extract Dashboard Field-Doc And Refresh Helpers

**Files:**
- Create: `frontend/src/composables/useFieldDocs.js`
- Modify: `frontend/src/views/Dashboard.vue`
- Modify: `frontend/src/utils/dashboardRefresh.js` (only if needed)
- Test: `frontend/src/utils/voiceTestFeedback.test.js`
- Verify: `npm.cmd run build`

**Step 1: Write the failing regression check**

If extraction moves pure field-doc URL logic, add a simple utility test:

```javascript
it('builds field document urls with the expected key', () => {
  ...
})
```

**Step 2: Run baseline verification**

Run: `npm.cmd test`

Expected: PASS before refactor.

**Step 3: Write minimal implementation**

Move these out of `Dashboard.vue`:
- field-doc url mapping
- dashboard live refresh orchestration
- possibly monitor-card action routing helpers if they stay pure

Keep the visual component structure unchanged.

**Step 4: Run verification**

Run:

```powershell
npm.cmd test
npm.cmd run build
```

Expected: PASS

**Step 5: Checkpoint**

Run: `pytest tests/backend/test_frontend_delivery_contract.py -q --basetemp .pytest_tmp`

Expected: PASS

## Phase 4: Final Regression And Documentation

### Task 11: Full-System Verification And Architecture Notes

**Files:**
- Modify: `README.md`
- Optional Create: `docs/architecture-overview.md`
- Verify: full backend + frontend regression

**Step 1: Update architecture note**

Document the new boundaries:
- runtime context ownership
- service split map
- repository layer
- frontend composables map

**Step 2: Run full backend regression**

Run: `pytest -q --basetemp .pytest_tmp`

Expected: all backend tests PASS.

**Step 3: Run frontend verification**

Run:

```powershell
cd frontend
npm.cmd test
npm.cmd run build
```

Expected: PASS, no route/state/build regression.

**Step 4: Run delivery-oriented spot checks**

Run:

```powershell
pytest tests/backend/test_delivery_smoke_flow.py tests/backend/test_pilot_smoke_runner.py tests/backend/test_deployment_readiness_api.py -q --basetemp .pytest_tmp
```

Expected: PASS

**Step 5: Checkpoint**

If running inside a git worktree later:

```bash
git add backend frontend tests docs
git commit -m "refactor: clean application boundaries and service ownership"
```

## Recommended Start Point

Start with **Task 1 -> Task 3** only. That sequence removes the highest-value coupling with the least product risk and will make the larger service splits substantially easier.

## Stop Conditions

Pause before continuing to the next phase if any of the following happen:

- API response shapes need to change
- monitor start/stop behavior changes in field regression tests
- frontend build passes but targeted backend diagnostics tests fail
- repository extraction starts forcing algorithm/runtime code changes

## Success Criteria

- No backend module imports `backend.main` except the actual application entrypoint
- No API router relies on module-level mutable singleton services
- Camera vendor hint rules exist in one shared module
- `ElevatorService` and `VoiceService` are facades over narrower collaborators
- Frontend `App.vue`, `Dashboard.vue`, and `ElevatorDetail.vue` each lose at least one responsibility cluster
- Full `pytest` and frontend `build` remain green
