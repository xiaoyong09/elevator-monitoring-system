# 监控运行时加固与预览链路重构 Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 修复现场最关键的监控链路问题，补上自动重连、首帧状态、持续预览和语音测试闭环。

**Architecture:** 保留现有单机 FastAPI + Vue 结构，在后端监控器中引入流状态模型和预览/处理双帧通道；前端改为消费新的健康状态并在详情页使用持续预览；语音测试通过后端接口闭环，不再只做前端提示。

**Tech Stack:** Python 3.12, FastAPI, OpenCV, Vue 3, Pinia, Vitest, Pytest

---

### Task 1: 为监控器补齐运行时状态与自动重连

**Files:**
- Modify: `backend/core/elevator_monitor.py`
- Test: `tests/backend/test_monitor_runtime_regressions.py`
- Test: `tests/backend/test_monitor_diagnostics_api.py`

**Step 1: Write the failing tests**

- 增加“首帧前处于 waiting_for_frame”
- 增加“连续读帧失败后进入 reconnecting 并断开连接状态”
- 增加“diagnostics 包含 stream_state、last_frame_age_seconds、reconnect_attempts”

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

**Step 3: Write minimal implementation**

- 在 `ElevatorConfig` 中增加运行时阈值配置
- 在 `ElevatorMonitor` 中增加状态字段、预览帧字段、重连逻辑
- 更新 diagnostics 输出

**Step 4: Run tests to verify they pass**

Run: `pytest tests/backend/test_monitor_runtime_regressions.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

### Task 2: 拆开预览链路并新增 MJPEG 预览接口

**Files:**
- Modify: `backend/api/elevators.py`
- Modify: `backend/core/elevator_monitor.py`
- Test: `tests/backend/test_elevator_api_contract.py`
- Test: `tests/backend/test_monitor_diagnostics_api.py`

**Step 1: Write the failing tests**

- 增加预览接口路由存在性测试
- 增加有帧时预览接口可返回流式响应

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_elevator_api_contract.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

**Step 3: Write minimal implementation**

- 新增 `/api/elevators/{id}/preview.mjpg`
- `snapshot` 改为优先返回预览帧

**Step 4: Run tests to verify they pass**

Run: `pytest tests/backend/test_elevator_api_contract.py tests/backend/test_monitor_diagnostics_api.py -q --basetemp .pytest_tmp`

### Task 3: 更新前端健康模型和详情页/大屏预览行为

**Files:**
- Modify: `frontend/src/utils/monitorDiagnostics.js`
- Modify: `frontend/src/views/ElevatorDetail.vue`
- Modify: `frontend/src/views/Dashboard.vue`
- Modify: `frontend/src/views/ElevatorConfig.vue`
- Test: `frontend/src/utils/monitorDiagnostics.test.js`

**Step 1: Write the failing tests**

- 增加 `waiting_for_frame` / `stale` / `reconnecting` 的健康模型断言

**Step 2: Run tests to verify they fail**

Run: `npm.cmd test -- --run frontend/src/utils/monitorDiagnostics.test.js`

**Step 3: Write minimal implementation**

- 让 diagnostics 正常识别新字段
- 详情页使用 MJPEG 预览，并在启动后自动等待首帧
- 大屏增加抓拍自动刷新与页面恢复时自动拉取
- 配置页校准与 ROI 页面使用更准确的状态提示

**Step 4: Run tests to verify they pass**

Run: `npm.cmd test -- --run frontend/src/utils/monitorDiagnostics.test.js`

### Task 4: 补齐语音测试后端闭环

**Files:**
- Modify: `backend/services/voice_service.py`
- Modify: `backend/api/config.py`
- Modify: `backend/main.py`
- Modify: `frontend/src/views/Settings.vue`
- Test: `tests/backend/test_services_compile.py`
- Test: `tests/backend/test_write_auth.py`

**Step 1: Write the failing tests**

- 增加测试语音接口存在与成功返回
- 增加配置变更后语音服务可重载

**Step 2: Run tests to verify they fail**

Run: `pytest tests/backend/test_services_compile.py tests/backend/test_write_auth.py -q --basetemp .pytest_tmp`

**Step 3: Write minimal implementation**

- 给 `VoiceService` 增加运行时重配置
- 新增测试语音接口
- 设置页测试按钮真实调用后端
- UI 文案明确为本机 TTS 测试

**Step 4: Run tests to verify they pass**

Run: `pytest tests/backend/test_services_compile.py tests/backend/test_write_auth.py -q --basetemp .pytest_tmp`

### Task 5: 跑回归验证

**Files:**
- Modify: `tests/backend/test_monitor_runtime_regressions.py`
- Modify: `tests/backend/test_monitor_diagnostics_api.py`
- Modify: `frontend/src/utils/monitorDiagnostics.test.js`

**Step 1: Run backend regression**

Run: `pytest tests/backend/test_monitor_diagnostics_api.py tests/backend/test_monitor_runtime_regressions.py tests/backend/test_elevator_api_contract.py tests/backend/test_services_compile.py tests/backend/test_write_auth.py -q --basetemp .pytest_tmp`

**Step 2: Run frontend regression**

Run: `npm.cmd test -- --run frontend/src/utils/monitorDiagnostics.test.js`

**Step 3: Run build verification**

Run: `npm.cmd run build`

**Step 4: Record remaining risks**

- 摄像头厂商对讲能力仍未实现
- 海康/大华真实流兼容性仍需现场验证
