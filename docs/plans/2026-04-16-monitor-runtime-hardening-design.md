# 监控运行时加固与预览链路重构设计

## 目标

解决现场暴露的 P0 问题：

- 已连接但无法读帧后不会自动恢复
- 启动后首帧未到时前端误判“已连接”
- 摄像头断电或断流后仍显示在线
- 监控画面不是持续预览而是静态抓拍
- 语音测试按钮没有真实后端闭环

## 设计结论

本次不重写整体架构，保留现有 FastAPI + Vue + SQLite + OpenCV 单机方案，只对运行时状态、预览输出和语音测试闭环做局部重构。

### 方案对比

#### 方案 A：继续在现有抓拍接口上打补丁

- 优点：改动最小
- 缺点：无法从根上解决“旧帧仍算可用”“预览不连续”“断流状态不准”

#### 方案 B：引入运行时流状态模型，并增加单独预览链路

- 优点：能同时解决首帧、断流、自动重连、预览不实时几个问题
- 缺点：涉及后端监控循环、诊断接口和前端页面联动

#### 方案 C：直接上完整 WebRTC/厂商 SDK 预览与对讲

- 优点：长期能力最强
- 缺点：实现成本高，超出当前交付窗口

推荐采用 **方案 B**。它能在当前代码基础上闭合主要现场问题，同时不给系统引入过重的新依赖。

## 详细设计

### 1. 监控运行时状态模型

在 `ElevatorMonitor` 中新增流健康状态，而不是只靠 `is_connected` 和 `latest_frame_available` 两个布尔值。

新增概念：

- `stream_state`：`disconnected` / `connecting` / `waiting_for_frame` / `streaming` / `stale` / `reconnecting` / `error`
- `first_frame_received`
- `last_frame_age_seconds`
- `reconnect_attempts`
- `stale_after_seconds`
- `max_read_failures`

规则：

- `connect()` 成功只表示 RTSP 句柄打开，不等于首帧可用
- 首帧读取成功后才进入 `streaming`
- 连续读帧失败达到阈值后标记 `reconnecting`，释放 capture 并自动重连
- 长时间没有新帧时标记 `stale`，并让前端显示为异常

### 2. 预览链路与算法链路拆分

目前 `_latest_frame` 只在处理帧时更新，导致预览刷新频率被算法采样频率限制。重构后拆成：

- `latest_preview_frame`：每次成功读帧都更新
- `latest_processed_frame`：仅算法处理时更新

后果：

- `/snapshot` 直接返回最新预览帧
- 新增 MJPEG 预览接口供详情页持续播放
- 算法仍保持低频采样，不必为了预览去拉高处理频率

### 3. 前端展示策略

#### 详情页

- 优先使用 MJPEG 预览
- 启动监控后自动轮询 diagnostics，直到首帧就绪
- 页面重新可见时自动刷新 diagnostics 和统计

#### 大屏 / 列表页

- 保留轻量预览，使用定时刷新抓拍 URL
- 页面重新可见时重新拉取状态与 diagnostics

### 4. 语音测试闭环

当前“测试语音”只有前端提示，没有真实调用。重构后：

- 后端增加测试语音接口
- 配置保存后可即时作用到运行中的语音服务
- 前端测试按钮真正调用后端
- 页面文案明确为“本机 TTS 播放测试”，避免误解为摄像头对讲

本次不实现厂商摄像头对讲。摄像头喇叭输出需要单独的厂商能力适配层，后续再做。

## 错误处理

- `snapshot` 和 `preview` 在无可用帧时返回带 diagnostics 的错误
- 自动重连失败时保留最近错误和重连次数
- 语音测试接口返回运行时状态，便于现场判断是未启用、无引擎还是播放排队

## 测试策略

先补失败测试，再写实现：

- 监控器首次启动时状态流转
- 连续读帧失败后自动进入重连
- diagnostics 返回新字段和新语义
- 预览接口在有帧时持续输出
- 配置语音测试接口可调用并返回状态
- 前端健康模型识别 `waiting_for_frame` / `stale` / `reconnecting`

## 影响范围

- 后端：`backend/core/elevator_monitor.py`、`backend/services/elevator_service.py`、`backend/api/elevators.py`、`backend/api/config.py`、`backend/services/voice_service.py`、`backend/main.py`
- 前端：`frontend/src/views/ElevatorDetail.vue`、`frontend/src/views/Dashboard.vue`、`frontend/src/views/ElevatorConfig.vue`、`frontend/src/views/Settings.vue`、`frontend/src/utils/monitorDiagnostics.js`
- 测试：`tests/backend/*`、`frontend/src/utils/*.test.js`
