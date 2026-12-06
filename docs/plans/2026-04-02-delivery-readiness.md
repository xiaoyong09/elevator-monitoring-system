# Delivery Readiness Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Repair the current elevator monitoring project so it becomes a runnable, testable, pilot-deployable delivery candidate.

**Architecture:** Keep the existing Vue 3 + FastAPI + OpenCV structure, but prioritize operational recovery over new features. First restore backend syntax and startup, then close missing API flows, then add verification and deployment assets needed for pilot delivery.

**Tech Stack:** Python 3.12, FastAPI, SQLite, OpenCV, Vue 3, Vite, Pinia, Element Plus

---

### Task 1: 建立交付修复基线

**Files:**
- Create: `requirements-dev.txt`
- Create: `tests/backend/test_smoke_startup.py`
- Modify: `README.md`

**Step 1: Write the failing test**

```python
from pathlib import Path


def test_backend_entrypoint_exists():
    assert Path("backend/main.py").exists()
```

**Step 2: Run test to verify it fails if scaffold is missing**

Run: `pytest tests/backend/test_smoke_startup.py -v`
Expected: If `pytest` is not installed, command fails and confirms dev test scaffolding is incomplete.

**Step 3: Write minimal implementation**

Create `requirements-dev.txt`:

```txt
pytest>=8.0.0
```

Create `tests/backend/test_smoke_startup.py` with the test above.

Add a short section to `README.md` documenting dev verification commands:

```md
## 开发验证

- `python -m compileall backend`
- `pytest tests/backend -v`
- `cd frontend && npm run build`
```

**Step 4: Run test to verify it passes**

Run: `pip install -r requirements-dev.txt`
Run: `pytest tests/backend/test_smoke_startup.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add requirements-dev.txt tests/backend/test_smoke_startup.py README.md
git commit -m "chore: add dev verification baseline"
```

### Task 2: 修复后端模型层语法错误

**Files:**
- Modify: `backend/models/elevator.py`
- Modify: `backend/models/alarm.py`
- Test: `tests/backend/test_models_compile.py`

**Step 1: Write the failing test**

```python
import py_compile


def test_models_compile():
    py_compile.compile("backend/models/elevator.py", doraise=True)
    py_compile.compile("backend/models/alarm.py", doraise=True)
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_models_compile.py -v`
Expected: FAIL with syntax or indentation errors in model files.

**Step 3: Write minimal implementation**

Fix in `backend/models/elevator.py`:
- repair broken enum string literals
- repair broken inline comments that merged into code
- ensure dataclass fields are each on valid lines

Fix in `backend/models/alarm.py`:
- repair broken enum member formatting
- fix `from_json` indentation
- repair broken string literals in display maps and descriptions

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_models_compile.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add backend/models/elevator.py backend/models/alarm.py tests/backend/test_models_compile.py
git commit -m "fix: restore backend model syntax"
```

### Task 3: 修复服务层与算法层编译错误

**Files:**
- Modify: `backend/services/database.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `backend/core/motion_detector.py`
- Test: `tests/backend/test_core_compile.py`

**Step 1: Write the failing test**

```python
import py_compile


def test_services_and_core_compile():
    py_compile.compile("backend/services/database.py", doraise=True)
    py_compile.compile("backend/services/alarm_service.py", doraise=True)
    py_compile.compile("backend/core/motion_detector.py", doraise=True)
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_core_compile.py -v`
Expected: FAIL with indentation errors.

**Step 3: Write minimal implementation**

Repair:
- `backend/services/database.py` broken indentation in `get_alarms`
- `backend/services/alarm_service.py` broken indentation around queue push
- `backend/core/motion_detector.py` broken merged lines around `diff_running` and light-change logic

Do not refactor behavior yet; only restore valid execution.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_core_compile.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add backend/services/database.py backend/services/alarm_service.py backend/core/motion_detector.py tests/backend/test_core_compile.py
git commit -m "fix: restore service and core module syntax"
```

### Task 4: 修复后端启动链路

**Files:**
- Modify: `backend/main.py`
- Modify: `backend/api/config.py`
- Modify: `backend/api/elevators.py`
- Modify: `backend/api/alarms.py`
- Test: `tests/backend/test_app_import.py`

**Step 1: Write the failing test**

```python
import importlib


def test_app_import():
    module = importlib.import_module("backend.main")
    assert module.app is not None
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_app_import.py -v`
Expected: FAIL because imports or syntax are still broken.

**Step 3: Write minimal implementation**

Repair startup chain:
- fix merged lines and broken string literals in `backend/main.py`
- ensure config router imports are valid in `backend/api/config.py`
- ensure request/response model string literals and JSON response blocks are valid in `backend/api/elevators.py`
- ensure alarm API signatures match service method parameters in `backend/api/alarms.py`

Important:
- `AlarmService.get_alarms()` currently lacks `alarm_type`; either add that parameter in service or stop passing it from API.
- keep API contracts stable where possible.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_app_import.py -v`
Run: `python backend/main.py`
Expected: import test PASS; app starts and exposes `/health`.

**Step 5: Commit**

```bash
git add backend/main.py backend/api/config.py backend/api/elevators.py backend/api/alarms.py tests/backend/test_app_import.py
git commit -m "fix: restore backend startup path"
```

### Task 5: 补齐前后端缺失接口闭环

**Files:**
- Modify: `backend/api/elevators.py`
- Modify: `backend/services/elevator_service.py`
- Modify: `backend/core/elevator_monitor.py`
- Test: `tests/backend/test_elevator_api_contract.py`

**Step 1: Write the failing test**

```python
from backend.api import elevators


def test_snapshot_and_calibrate_routes_exist():
    paths = {route.path for route in elevators.router.routes}
    assert "/api/elevators/{elevator_id}/snapshot" in paths
    assert "/api/elevators/{elevator_id}/calibrate" in paths
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_elevator_api_contract.py -v`
Expected: FAIL because routes do not exist yet.

**Step 3: Write minimal implementation**

Add:
- `GET /api/elevators/{elevator_id}/snapshot`
  - return latest frame as image response if monitor is running
  - return clear 404/400 if unavailable
- `POST /api/elevators/{elevator_id}/calibrate`
  - collect sample frames from monitor
  - call monitor auto-calibrate
  - return updated config payload

If no running monitor exists:
- return a clear error payload

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_elevator_api_contract.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add backend/api/elevators.py backend/services/elevator_service.py backend/core/elevator_monitor.py tests/backend/test_elevator_api_contract.py
git commit -m "feat: add snapshot and calibrate API flow"
```

### Task 6: 修复前端与真实接口对齐

**Files:**
- Modify: `frontend/src/stores/elevator.js`
- Modify: `frontend/src/views/Dashboard.vue`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/ElevatorConfig.vue`
- Modify: `frontend/src/views/AlarmList.vue`

**Step 1: Write the failing test**

Create a manual verification checklist in `tests/frontend/manual_api_alignment.md`:

```md
- Dashboard loads without broken image requests
- Elevator detail page can load stats and snapshot
- Config page can save ROI and call calibrate
- Alarm list can update status without request mismatch
```

**Step 2: Run verification to confirm current mismatch**

Run: `cd frontend && npm run build`
Expected: PASS build but runtime mismatch remains; verify missing endpoints manually in browser console/network.

**Step 3: Write minimal implementation**

Align frontend with backend:
- centralize API base URL if needed
- stop using endpoints that do not exist
- ensure stats fields match actual backend response shape
- ensure ROI drawing events are actually bound to canvas or image container
- ensure alarm actions reflect actual API result and refresh data afterward

**Step 4: Run test to verify it passes**

Run: `cd frontend && npm run build`
Run: open app and execute checklist in `tests/frontend/manual_api_alignment.md`
Expected: build PASS, no main-path 404s for snapshot/calibrate/status operations.

**Step 5: Commit**

```bash
git add frontend/src/stores/elevator.js frontend/src/views/Dashboard.vue frontend/src/views/ElevatorDetail.vue frontend/src/views/ElevatorConfig.vue frontend/src/views/AlarmList.vue tests/frontend/manual_api_alignment.md
git commit -m "fix: align frontend with backend API contracts"
```

### Task 7: 建立最小业务闭环验证

**Files:**
- Create: `tests/backend/test_alarm_flow.py`
- Modify: `backend/services/alarm_service.py`
- Modify: `backend/services/database.py`

**Step 1: Write the failing test**

```python
from backend.models.alarm import AlarmStatus


def test_alarm_status_flow():
    assert AlarmStatus.PENDING.value == "pending"
```

Add follow-up smoke assertions later for:
- create alarm
- start handle
- resolve

**Step 2: Run test to verify baseline is incomplete**

Run: `pytest tests/backend/test_alarm_flow.py -v`
Expected: initial trivial test passes, then extend it until service flow fails.

**Step 3: Write minimal implementation**

Expand test and implementation until this flow passes:
- create trap alarm
- read pending alarms
- mark handling
- mark resolved
- verify persisted status transitions

Prefer using a temporary SQLite database path in tests.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_alarm_flow.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add tests/backend/test_alarm_flow.py backend/services/alarm_service.py backend/services/database.py
git commit -m "test: verify alarm lifecycle flow"
```

### Task 8: 补齐试点部署资产

**Files:**
- Create: `deploy/windows/README.md`
- Create: `deploy/windows/start_backend.bat`
- Create: `deploy/windows/check_env.bat`
- Modify: `启动系统.bat`
- Modify: `快速启动指南.md`
- Modify: `部署测试指南.md`

**Step 1: Write the failing test**

Create `tests/deploy/manual_pilot_checklist.md`:

```md
- Python installed
- backend starts
- frontend dist exists
- config file readable
- data and logs directories writable
```

**Step 2: Run verification to confirm assets are missing**

Check that `deploy/windows` does not exist and current startup script only starts backend.

**Step 3: Write minimal implementation**

Add:
- environment check script
- backend startup helper
- clearer Windows pilot deployment readme
- update batch script to verify frontend dist or explain dev mode requirement
- sync docs with actual runnable steps

**Step 4: Run test to verify it passes**

Run:
- `deploy/windows/check_env.bat`
- `python backend/main.py`
- `cd frontend && npm run build`

Expected: pilot checklist can be completed without guessing missing steps.

**Step 5: Commit**

```bash
git add deploy/windows/README.md deploy/windows/start_backend.bat deploy/windows/check_env.bat 启动系统.bat 快速启动指南.md 部署测试指南.md tests/deploy/manual_pilot_checklist.md
git commit -m "docs: add pilot deployment assets"
```

### Task 9: 补齐运行期观测与错误定位能力

**Files:**
- Modify: `backend/main.py`
- Modify: `backend/services/voice_service.py`
- Create: `backend/utils/logging_config.py`
- Modify: `config/system.json`

**Step 1: Write the failing test**

```python
from pathlib import Path


def test_log_path_configured():
    assert Path("config/system.json").exists()
```

Then extend the check to confirm log configuration is loaded and usable.

**Step 2: Run test to verify current observability is weak**

Run: `pytest tests/backend/test_logging_config.py -v`
Expected: FAIL until logging config file or loader is added.

**Step 3: Write minimal implementation**

Add:
- structured startup logging
- service startup/shutdown logs
- RTSP connect failure logs with elevator id
- calibration failure logs
- voice playback failure logs

Avoid overengineering; file logging plus readable console logs are enough for pilot stage.

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_logging_config.py -v`
Run: `python backend/main.py`
Expected: PASS plus visible startup logs.

**Step 5: Commit**

```bash
git add backend/main.py backend/services/voice_service.py backend/utils/logging_config.py config/system.json tests/backend/test_logging_config.py
git commit -m "chore: add pilot-stage logging"
```

### Task 10: 完成试点验收材料收口

**Files:**
- Modify: `测试记录表.md`
- Modify: `部署测试指南.md`
- Create: `docs/pilot-acceptance-checklist.md`

**Step 1: Write the failing test**

Create a checklist skeleton asserting these artifacts exist:

```python
from pathlib import Path


def test_acceptance_docs_exist():
    assert Path("docs/pilot-acceptance-checklist.md").exists()
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/backend/test_acceptance_docs.py -v`
Expected: FAIL because final acceptance doc does not exist.

**Step 3: Write minimal implementation**

Produce:
- pilot acceptance checklist
- updated test record with concrete steps
- deployment guide aligned with actual scripts and interfaces

Checklist must include:
- environment
- RTSP connectivity
- ROI validation
- alarm scenario validation
- result logging
- sign-off fields

**Step 4: Run test to verify it passes**

Run: `pytest tests/backend/test_acceptance_docs.py -v`
Expected: PASS

**Step 5: Commit**

```bash
git add 测试记录表.md 部署测试指南.md docs/pilot-acceptance-checklist.md tests/backend/test_acceptance_docs.py
git commit -m "docs: finalize pilot acceptance package"
```

---

## 阶段里程碑

### Milestone A: 可运行

完成任务：
- Task 1
- Task 2
- Task 3
- Task 4

验收：
- `python backend/main.py` 可启动
- `python -m compileall backend` 通过

### Milestone B: 可联调

完成任务：
- Task 5
- Task 6
- Task 7

验收：
- 前后端主链路跑通
- 快照、配置、报警处理可用

### Milestone C: 可试点部署

完成任务：
- Task 8
- Task 9
- Task 10

验收：
- 有部署脚本
- 有验收清单
- 有问题定位能力

---

## 推荐工期

- Milestone A: 1-2 天
- Milestone B: 2-4 天
- Milestone C: 1-2 天

总计：
- 试点交付版预计 `4-8 个工作日`

前提：
- 需求不扩张
- 只追求单机试点
- 使用现有技术栈

---

## 执行注意事项

- 不要一开始就重构架构。
- 不要同时改算法和前后端契约，避免定位困难。
- 先让系统跑起来，再优化检测效果。
- 每完成一个任务都要跑验证命令，不要积攒到最后。

---

Plan complete and saved to `docs/plans/2026-04-02-delivery-readiness.md`.

Two execution options:

**1. Subagent-Driven (this session)** - I dispatch fresh subagent per task, review between tasks, fast iteration

**2. Parallel Session (separate)** - Open new session with executing-plans, batch execution with checkpoints
