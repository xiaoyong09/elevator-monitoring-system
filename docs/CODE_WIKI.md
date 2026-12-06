# 电梯智能监测与语音交互系统 — Code Wiki

> 本文档是对仓库 `电梯监控系统` 的结构化代码导览，覆盖整体架构、模块职责、关键类与函数、依赖关系与运行方式。
> 定位：**电梯辅助预警与联调验证系统**，用于辅助值守与现场联调，不替代人工应急系统。

---

## 目录

1. [项目概览](#1-项目概览)
2. [整体架构](#2-整体架构)
3. [目录结构](#3-目录结构)
4. [后端核心层（backend/core）](#4-后端核心层backendcore)
5. [后端服务层（backend/services）](#5-后端服务层backendservices)
6. [后端 API 层（backend/api）](#6-后端-api-层backendapi)
7. [数据模型层（backend/models）](#7-数据模型层backendmodels)
8. [仓储层（backend/repositories）](#8-仓储层backendrepositories)
9. [运行时上下文与入口（backend/runtime_context、main）](#9-运行时上下文与入口backendruntime_contextmain)
10. [工具层（backend/utils）](#10-工具层backendutils)
11. [前端架构（frontend）](#11-前端架构frontend)
12. [配置文件](#12-配置文件)
13. [依赖关系总览](#13-依赖关系总览)
14. [数据流与核心链路](#14-数据流与核心链路)
15. [项目运行方式](#15-项目运行方式)
16. [部署与发布](#16-部署与发布)
17. [测试体系](#17-测试体系)
18. [关键约束与工程约定](#18-关键约束与工程约定)

---

## 1. 项目概览

### 1.1 系统定位
基于视频分析的电梯困人检测与语音交互系统，通过纯软件方式实现低成本、高可靠的电梯监控。系统通过分析网络摄像机的 RTSP 视频流，结合光流、帧差、背景差分、AI 视觉等多模态算法，识别电梯运行状态（运行 / 静止 / 困人 / 挡门），并触发分级报警、语音安抚、工单派发等闭环流程。

### 1.2 核心功能
| 模块 | 能力 |
|------|------|
| 困人报警检测 | 自动识别电梯异常停止状态，支持语音安抚 |
| 挡门语音警示 | 门长时间未关闭时自动播放警示语音 |
| 反复开关门报警 | 短时间内反复开关门触发异常告警 |
| 实时视频监控 | 多路电梯视频流实时监控（MJPEG / WebSocket） |
| Web 可视化配置 | 浏览器进行 ROI 标定、参数调整、自动校准 |
| 工单闭环 | 报警自动建单 → 派发 → 微信通知 → 催办 → 关闭 |
| 生命周期管理 | 电梯建档、年检、维保、报废全生命周期台账 |
| 审计留痕 | 配置变更、报警处置、工单流转全量审计日志 |

### 1.3 技术亮点
- **四态状态机**：`IDLE → RUNNING → SUSPECT → ALARM`
- **光流 + 帧差双模检测**：抗光照干扰，区分运行与静止
- **动态 ROI 屏蔽**：自动排除广告屏等干扰区域
- **AI 视觉复核**：可选的低频 YOLO 推理，复核乘员状态
- **情感化交互**：分级报警，先安抚后警示
- **状态机上下文保护**：运行时调参不重置 `trap_timer` / `last_alarm_time`，避免漏报

### 1.4 技术栈
| 层级 | 技术 |
|------|------|
| 后端框架 | FastAPI + Uvicorn (Python 3.9+) |
| 视频处理 | OpenCV (4.x / 5.x 兼容) + NumPy |
| AI 推理 | OpenCV DNN (ONNX) / Ultralytics YOLO |
| 数据库 | SQLite (WAL 模式) |
| 语音 | pyttsx3 / gTTS / 自定义 HTTP TTS |
| 前端框架 | Vue 3 (Composition API) + Vite |
| 状态管理 | Pinia |
| UI 库 | Element Plus (按需引入 + 中文化) |
| 路由 | Vue Router 4 |
| HTTP 客户端 | Axios |
| 实时通信 | WebSocket (FastAPI WebSocket) |
| 测试 | Vitest (前端) / pytest (后端) |
| 打包 | PyInstaller (后端 EXE) + Vite build (前端 dist) |

---

## 2. 整体架构

### 2.1 分层架构

```
┌──────────────────────────────────────────────────────────────┐
│                     前端 (Vue 3 + Vite)                       │
│  Views ─ Components ─ Composables ─ Stores ─ Utils            │
│  路由守卫(写操作鉴权) ─ Axios 拦截器 ─ WebSocket 客户端         │
└──────────────────────────────┬───────────────────────────────┘
                               │ HTTP /api + WS /ws
┌──────────────────────────────┴───────────────────────────────┐
│                  后端 (FastAPI + Uvicorn)                     │
│                                                               │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────────────┐ │
│  │  API 层     │ → │  服务层     │ → │  仓储层 + 数据库     │ │
│  │ (api/*.py)  │   │(services/*) │   │(repositories + db)  │ │
│  └─────────────┘   └──────┬──────┘   └─────────────────────┘ │
│                           │                                   │
│                   ┌───────┴────────┐                          │
│                   │  核心算法层    │                          │
│                   │ (core/*.py)    │                          │
│                   │  状态机        │                          │
│                   │  门检测        │                          │
│                   │  运动检测      │                          │
│                   │  乘员检测      │                          │
│                   │  AI 视觉       │                          │
│                   │  ROI 管理      │                          │
│                   │  电梯监控器    │                          │
│                   └────────────────┘                          │
│                                                               │
│  运行时上下文 (RuntimeContext) ── 绑定到 app.state             │
└──────────────────────────────────────────────────────────────┘
                               │
                  ┌────────────┴────────────┐
                  │  外部依赖                │
                  │  RTSP 摄像机            │
                  │  微信公众号 API         │
                  │  自定义 TTS 端点        │
                  │  Rust 监控引擎 (可选)   │
                  └─────────────────────────┘
```

### 2.2 关键设计原则
1. **RuntimeContext 模式**：所有服务实例绑定到 `app.state.runtime`（[runtime_context.py](../backend/runtime_context.py)），避免全局变量，便于测试与生命周期管理。
2. **薄仓储 + 厚服务**：仓储层仅作为持久化解耦边界，业务逻辑集中在服务层。
3. **事件驱动**：`ElevatorMonitor` 通过回调（`on_alarm` / `on_state_change` 等）驱动上层服务，避免轮询。
4. **异步回调桥接**：检测器在同步线程中触发回调，通过 `schedule_async_callback` 桥接到 FastAPI 事件循环。
5. **写操作鉴权**：通过 `require_write_access` 依赖统一拦截写操作，查看无需登录。
6. **后端连接韧性**：前端 Vite 代理熔断 + Axios 重连状态 + 顶栏横幅三层协同。

---

## 3. 目录结构

```
电梯监控系统/
├── backend/                          # 后端服务
│   ├── api/                          # API 路由层（11 个路由模块）
│   │   ├── alarms.py                 # 报警管理
│   │   ├── assignees.py              # 责任人管理
│   │   ├── audit.py                  # 审计日志
│   │   ├── auth.py                   # 认证状态
│   │   ├── config.py                 # 系统配置 + 自检
│   │   ├── elevator_lifecycle.py     # 生命周期事件
│   │   ├── elevators.py              # 电梯管理与监控
│   │   ├── monitoring.py             # WebSocket 实时推送
│   │   ├── validation.py             # 验收清单工作台
│   │   ├── wechat.py                 # 微信推送状态
│   │   └── work_orders.py            # 工单流转
│   ├── core/                         # 核心算法层
│   │   ├── ai_vision_detector.py     # AI 视觉复核检测器
│   │   ├── door_detector.py          # 门状态检测器
│   │   ├── elevator_monitor.py       # 电梯监控器（编排核心）
│   │   ├── motion_detector.py        # 运动检测器（光流+帧差）
│   │   ├── occupancy_detector.py     # 乘员检测器（背景差分）
│   │   ├── roi_manager.py            # ROI 管理
│   │   └── state_machine.py          # 状态机引擎
│   ├── models/                       # 领域模型
│   │   ├── alarm.py                  # 报警模型 + 工厂函数
│   │   ├── assignee.py               # 责任人模型
│   │   ├── config.py                 # SystemConfig 配置模型
│   │   ├── elevator.py               # 电梯聚合根
│   │   ├── elevator_lifecycle.py     # 生命周期事件模型
│   │   └── work_order.py             # 工单模型
│   ├── repositories/                 # 仓储层（薄封装）
│   │   ├── alarm_repository.py
│   │   ├── assignee_repository.py
│   │   ├── elevator_repository.py
│   │   └── work_order_repository.py
│   ├── services/                     # 服务层（26 个服务模块）
│   │   ├── alarm_evidence_service.py
│   │   ├── alarm_evidence_package_service.py
│   │   ├── alarm_service.py          # 报警事件服务
│   │   ├── audit_service.py          # 审计日志服务
│   │   ├── auth_service.py           # 认证辅助
│   │   ├── camera_capability_service.py
│   │   ├── camera_delivery_service.py
│   │   ├── camera_talkback.py        # 摄像机对讲适配器
│   │   ├── database.py               # SQLite 数据库服务
│   │   ├── deployment_readiness.py   # 部署就绪评估
│   │   ├── elevator_lifecycle_service.py
│   │   ├── elevator_service.py       # 电梯编排服务（核心）
│   │   ├── live_preview_service.py   # 实时预览流管理
│   │   ├── monitor_diagnostics_service.py
│   │   ├── monitor_lifecycle_service.py
│   │   ├── rust_monitor_engine_adapter.py
│   │   ├── stream_probe_service.py   # RTSP 取流探针
│   │   ├── validation_workbench_service.py
│   │   ├── voice_runtime_service.py
│   │   ├── voice_service.py          # 语音服务
│   │   ├── wechat_push_service.py    # 微信推送服务
│   │   └── work_order_service.py     # 工单服务
│   ├── utils/                        # 工具层
│   │   ├── elevator_directory.py     # 楼栋标签归一化
│   │   ├── opencv_compat.py          # OpenCV 跨版本兼容
│   │   └── rate_limited_log.py       # 限频日志
│   ├── main.py                       # FastAPI 入口
│   └── runtime_context.py            # 运行时上下文
├── config/
│   └── system.json                   # 系统配置文件
├── data/
│   ├── elevator.db                   # SQLite 数据库
│   └── validation/                   # 验收清单数据
├── deploy/windows/                   # Windows 部署脚本
├── dist/                             # 构建产物（EXE / ZIP）
├── docs/                             # 文档目录
├── frontend/                         # 前端工程
│   ├── src/
│   │   ├── components/               # 公共组件（9 个）
│   │   ├── composables/             # 组合式函数（3 个）
│   │   ├── router/                   # 路由配置
│   │   ├── stores/                   # Pinia 状态管理（6 个）
│   │   ├── styles/                   # 全局样式
│   │   ├── utils/                    # 工具函数（60+ 个）
│   │   ├── views/                    # 页面视图（12 个）
│   │   ├── App.vue                   # 根组件
│   │   └── main.js                   # Vue 应用入口
│   ├── tests/                        # 前端单元测试
│   ├── package.json
│   └── vite.config.js
├── elevator_backend.spec             # PyInstaller 打包配置
└── README.md
```

---

## 4. 后端核心层（backend/core）

### 4.1 [state_machine.py](../backend/core/state_machine.py) — 状态机引擎

**职责**：电梯运行状态机的实现，按 `IDLE → RUNNING → SUSPECT → ALARM` 状态流推进，融合门状态、运动状态、人员状态、困人超时、门堵与门循环等多源信号。

**主要枚举**：
- `ElevatorState`：`IDLE`、`RUNNING`、`SUSPECT`、`ALARM`
- `ElevatorEvent`：`DOOR_OPENED`、`DOOR_CLOSED`、`MOVEMENT_DETECTED`、`NO_MOVEMENT`、`PEOPLE_DETECTED`、`NO_PEOPLE`、`TIMER_EXPIRED`

**关键数据类**：
- `StateConfig`：状态机阈值配置。包含 `suspect_threshold=90`、`tip_notification_time=20`、`door_block_time=60`、`door_stable_time=3`、`alarm_cooldown=120`、`voice_cooling=300`、`motion_threshold=0.5`、`door_variance_threshold=500.0`、`consecutive_frames=5`、`people_absence_grace_time=3.0`、`uncertain_occupancy_confirm_time=2.5`、`door_cycle_window_seconds=120`、`door_cycle_count_threshold=3`、`door_cycle_cooldown=120`。
- `StateContext`：运行时上下文，包含 `trap_timer`、`door_timer`、`last_alarm_time`、`last_voice_time`、`consecutive_door_closed/open`、`is_door_locked`、`locked_reason` 等字段。

**主类 `StateMachine`**：
| 方法 | 说明 |
|------|------|
| `__init__(elevator_id, config=None)` | 初始化状态机，注册内部回调 |
| `register_callback(event, callback)` | 注册事件回调，支持 `on_state_change` / `on_alarm` / `on_door_block` / `on_door_cycle` / `on_notification` / `on_voice` |
| `update_door_status(is_door_open, delta_seconds=1.0, door_block_suppressed=False, door_cycle_suppressed=False)` | 更新门状态，处理门堵与门循环判定，用 `consecutive_frames` 防抖 |
| `update_motion_status(is_moving)` | 更新运动状态，门锁时直接返回；运动时重置 SUSPECT 计时并切到 RUNNING |
| `update_people_status(has_people, occupancy_state=None, delta_seconds=1.0)` | 更新人员状态，在 SUSPECT 下处理人员离开宽限时间 |
| `update_uncertain_occupancy_status(occupancy_state, delta_seconds=1.0) -> bool` | uncertain 状态确认时间达到阈值后切换到 SUSPECT |
| `tick(delta_seconds=1.0)` | 在 SUSPECT/RUNNING 累加 `trap_timer`，触发 tip 通知与 ALARM（受 `alarm_cooldown` 控制） |
| `process_frame(**kwargs) -> StateContext` | 统一入口，按当前状态分支推进 |
| `get_status() -> dict` | 返回当前状态与上下文快照 |
| `reset()` | 重置状态机（注意：运行时调参不应调用，见 [apply_elevator_settings](../backend/core/elevator_monitor.py)） |

### 4.2 [door_detector.py](../backend/core/door_detector.py) — 门状态检测

**职责**：通过分析门缝 ROI 区域灰度方差与边缘信息判断电梯门的开关状态。

**主类 `DoorDetector`**：
- 双阈值滞后设计：开 / 关使用不同阈值，避免临界状态抖动
- 连续 N 帧确认后翻转状态（防抖）
- `detect(frame) -> Tuple[bool, float]`：返回 `(is_door_open, variance)`

**派生类 `AdaptiveDoorDetector`**：
- 在方差基础上叠加 Canny 边缘检测（`edge_ratio > 0.3`）
- 基于历史最小值自适应校准阈值（`baseline = min*1.5`，下限 200）
- `detect(frame, calibrate=False)`：支持校准模式
- `get_calibration_status() -> dict`：返回校准状态

### 4.3 [motion_detector.py](../backend/core/motion_detector.py) — 运动检测

**职责**：融合 Farneback 光流法与帧差法判断电梯是否运行，并通过光照变化抑制避免误判。

**配置类 `MotionConfig`**：`flow_threshold=0.5`、`diff_threshold_ratio=0.1`、`flow_weight=0.6`、`diff_weight=0.4`、`flow_pyr_scale=0.5`、`flow_levels=3`、`flow_window_size=15`、`flow_iterations=3`、`flow_poly_n=5`、`flow_poly_sigma=1.2`、`diff_threshold=30`、`diff_block_size=8`。

**主类 `MotionDetector`**：
| 方法 | 说明 |
|------|------|
| `detect_optical_flow(prev_frame, curr_frame) -> Tuple[float, float]` | 调用 `cv2.calcOpticalFlowFarneback`，返回平均幅度与角度。**接受灰度输入直接处理**，避免冗余 BGR↔Gray 转换 |
| `detect_frame_diff(background, curr_frame) -> float` | 背景帧差，阈值化后返回差异像素比例 |
| `detect(frame) -> Tuple[bool, dict]` | 综合光流与帧差判定；当 `diff_running` 但 `flow_mag < flow_threshold*0.5` 时判为光照变化不算运动；返回统计字典（含 `flow_mag` / `flow_angle` / `diff_ratio` / `confidence` / `history_avg_flow`） |
| `update_background(frame)` | 以 `alpha=0.01` 缓慢更新背景 |
| `calibrate(frames, duration_seconds=10)` | 基于采样帧用均值与 p90 自动调整 `flow_threshold` / `diff_threshold_ratio` |
| `set_mask(mask)` | 设置运动检测掩码 |

### 4.4 [occupancy_detector.py](../backend/core/occupancy_detector.py) — 乘员检测

**职责**：在轿厢 ROI 内基于背景差分、形态学与轮廓形状特征判断无人 / 不确定 / 有人。

**枚举 `OccupancyState`**：`NONE`、`UNCERTAIN`、`PERSON`

**配置类 `OccupancyConfig`**：`diff_threshold=35`、`min_foreground_ratio=0.025`、`min_contour_area_ratio=0.018`、`person_confirm_seconds=1.0`、`baseline_update_alpha=0.02`

**主类 `OccupancyDetector`**：
| 方法 | 说明 |
|------|------|
| `update(frame, detection_roi, *, mask=None, delta_seconds=1.0) -> dict` | 核心入口。流程：裁剪 ROI → 灰度 + 高斯模糊 → absdiff + 阈值化 + 开闭运算 → 计算前景比例与最大轮廓 → 用 `_is_person_like`（高宽比 `height_ratio>=0.45` 且 `0.10<=width_ratio<=0.55`）判定 → 命中候选累加 `_person_seconds`，达阈值确认 PERSON；否则返回 UNCERTAIN |
| `reset()` | 重置基线与计时器 |

返回字段：`state` / `detected` / `confidence` / `reason` / `features`（含 `std` / `edge_ratio` / `contrast` / `area`）

### 4.5 [ai_vision_detector.py](../backend/core/ai_vision_detector.py) — AI 视觉复核

**职责**：可选的低频异步 AI 视觉检测器。通过后台线程执行 YOLO（OpenCV DNN ONNX 或 Ultralytics）推理，对轿厢 ROI 内目标进行识别与轻量跟踪，复核乘员状态。

**配置类 `AIVisionConfig`**：`enabled=False`、`backend="opencv_dnn_onnx"`、`model_path=""`、`input_size=320`、`confidence_threshold=0.35`、`nms_threshold=0.45`、`min_interval_seconds=1.0`、`trigger_mode="candidate"`、`person_confirm_threshold=0.55`、`dnn_engine="auto"`

**主类 `AIVisionDetector`**：
| 方法 | 说明 |
|------|------|
| `update(frame, detection_roi, *, mask=None, candidate_state="none", force=False) -> dict` | 主入口。检查启用 / 配置 / ROI / 帧 / 模型后提交后台任务；`_should_submit` 按 `min_interval_seconds` 与 `trigger_mode`（`always` 或 `person/uncertain` 时触发）控制频率 |
| `get_latest_result() -> dict` | 获取最近一次推理结果 |
| `get_status() -> dict` | 获取检测器状态 |
| `annotate_frame(frame, result) -> np.ndarray` | 在帧上绘制 AI ROI 框与检测框（person 绿色，其他橙色），含置信度 / track_id / dwell |
| `close()` | 停止后台线程 |
| `reset()` | 清空队列与跟踪轨迹 |

**关键内部方法**：`_ensure_worker` / `_worker_loop`（后台线程）、`_load_model`（按 backend 加载）、`_infer`、`_parse_yolo_output` / `_parse_ultralytics_results`、`_apply_lightweight_tracking`（基于中心点距离阈值 40 的轻量跟踪）

### 4.6 [roi_manager.py](../backend/core/roi_manager.py) — ROI 管理

**职责**：统一管理门缝、屏蔽区、检测区、楼层显示等 ROI，生成掩码、可视化绘制并支持持久化。

**数据类 `ROI`**：`id` / `name` / `type` (`door` / `mask` / `detection` / `floor_display`) / `x` / `y` / `width` / `height` / `color` / `enabled`

**主类 `ROIManager`**：
| 方法 | 说明 |
|------|------|
| `add_roi(roi) -> bool` | 添加 ROI（门缝类型不允许重复） |
| `remove_roi(roi_id)` / `update_roi(roi_id, **kwargs)` / `get_roi(roi_id)` | CRUD |
| `get_door_roi()` / `get_mask_rois()` / `get_detection_roi()` | 便捷访问器 |
| `generate_mask(frame_shape=None) -> np.ndarray` | 生成二值掩码：白底（255）+ 屏蔽区置 0；带缓存 |
| `generate_inverse_mask(frame_shape=None)` | 反向掩码 |
| `auto_detect_mask_regions(frames, threshold_var=1000.0) -> List[ROI]` | 基于多帧方差与形态学自动识别广告屏等高方差屏蔽区，过滤小于 50x50 的区域 |
| `draw_rois(frame, show_labels=True) -> np.ndarray` | 可视化绘制：门缝实线矩形、屏蔽区半透明填充 |
| `to_dict()` / `to_json()` / `from_dict()` / `from_json()` / `save(filepath)` / `load(filepath)` | 序列化与持久化 |

### 4.7 [elevator_monitor.py](../backend/core/elevator_monitor.py) — 电梯监控器（编排核心）

**职责**：组合状态机、门检测、运动检测、ROI 管理、帧处理与事件回调，处理一路 RTSP 视频流。

**配置类 `ElevatorConfig`**：包含所有运行时配置项（电梯信息、检测阈值、AI 视觉配置、流处理参数）。提供 `to_state_config()` / `to_motion_config()` / `to_ai_vision_config()` 转换方法。

**主类 `ElevatorMonitor`**：
| 方法 | 说明 |
|------|------|
| `connect(rtsp_url=None) -> bool` | 连接 RTSP 流，自动选择后端与 FFmpeg 选项 |
| `start()` / `stop()` | 启停监控线程 |
| `_process_loop()` | 主循环：动态采样（按状态调整 FPS）→ 读帧 → 处理帧 |
| `_process_frame(frame)` | 单帧处理：门检测 → 运动检测 → 乘员检测 → 楼层显示信号 → 状态机推进 → 发射事件 |
| `_fuse_motion_signal(...)` | 融合光流、帧差与楼层显示信号判定运动 |
| `_should_suppress_door_block(...)` | 挡门抑制判定（有人 / 不确定 / 门区运动时抑制，含宽限期） |
| `_track_frozen_frame(frame, captured_at)` | 冻结帧检测（签名比对 + 重复计数） |
| `apply_system_settings(system_config)` | 应用系统级配置（AI 视觉参数） |
| `apply_elevator_settings(elevator_record)` | 应用电梯级配置（**保留 trap_timer / last_alarm_time，不调用 reset()**） |
| `auto_calibrate(frames)` | 自动校准门阈值、运动阈值、自动屏蔽区 |
| `get_latest_frame()` / `get_evidence_frames_near(target_at, ...)` | 帧获取与证据帧收集 |
| `get_status()` / `get_diagnostics()` | 状态与诊断信息 |

**事件回调**：`on_frame` / `on_state_change` / `on_alarm` / `on_door_block` / `on_door_cycle` / `on_notification` / `on_stats`

---

## 5. 后端服务层（backend/services）

### 5.1 [database.py](../backend/services/database.py) — 数据库服务

**职责**：基于 SQLite（WAL 模式）的轻量数据持久化服务，统一管理电梯、责任人、报警、工单、生命周期事件。

**关键设计**：
- WAL 模式在 `_init_db` 中**仅初始化时设置一次**，避免每次连接重复设置
- 使用 `threading.Lock` 串行化写操作
- `_get_connection(write)` 上下文管理器
- `ELEVATOR_COLUMN_MIGRATIONS` 列迁移机制

**主要方法**：
- 电梯：`save_elevator` / `get_elevator` / `get_all_elevators` / `update_elevator_state` / `delete_elevator`（软删）
- 责任人：`create_assignee` / `save_assignee` / `get_assignees` / `get_assignee`
- 报警：`save_alarm` / `get_alarm` / `get_alarms(filters)` / `get_pending_alarms` / `update_alarm_status` / `get_alarm_stats` / `get_alarm_trend`
- 工单：`save_work_order` / `get_work_order` / `get_work_orders(filters)`
- 生命周期：`save_elevator_lifecycle_event` / `get_elevator_lifecycle_event` / `get_elevator_lifecycle_events` / `delete_elevator_lifecycle_event`

### 5.2 [elevator_service.py](../backend/services/elevator_service.py) — 电梯编排服务（核心）

**职责**：电梯与监控编排的应用服务，整合仓库、报警服务、工单服务、监控生命周期、诊断、Rust 引擎适配、直播预览与报警证据捕获。

**关键方法分组**：

| 分组 | 方法 |
|------|------|
| 电梯管理 | `create_elevator` / `get_elevator` / `get_all_elevators` / `update_elevator` / `delete_elevator` / `update_door_baseline_tracking` / `confirm_door_baseline` |
| 监控生命周期 | `start_monitor` / `stop_monitor` / `restart_monitor` / `get_monitor` / `start_all_monitors` / `stop_all_monitors` / `apply_system_config_to_monitors` / `shutdown` |
| 直播预览 | `get_live_preview_source` / `_build_live_preview_settings` |
| 诊断 | `get_monitor_diagnostics` / `get_cached_monitor_status` / `is_monitor_running` / `_attach_diagnostics_guidance`（按 stream_state / last_error 给出中文指引） |
| 报警后处理 | `start_alarm_post_processor` / `stop_alarm_post_processor` / `_enqueue_alarm_post_processing` / `_process_alarm_post_job`（生成快照、触发证据帧、自动建单） |
| 报警回调 | `_handle_alarm` / `_handle_door_block` / `_handle_door_cycle` / `_handle_state_change` / `_handle_notification` / `_handle_monitor_stats` |
| 状态聚合 | `get_all_status` / `get_elevator_stats` / `get_alarming_elevators` |
| 证据保存 | `_save_alarm_snapshot` / `_save_alarm_evidence_frame` / `_attach_alarm_evidence_frames` / `_annotate_alarm_snapshot_frame` |

**组合子服务**：`MonitorLifecycleService`、`MonitorDiagnosticsService`、`AlarmEvidenceService`、`LivePreviewManager`、`RustMonitorEngineAdapter`、`WorkOrderService`

### 5.3 [alarm_service.py](../backend/services/alarm_service.py) — 报警事件服务

**职责**：报警事件创建、流转、订阅与异步处理。

**数据类 `AlarmEvent`**：封装 `Alarm` + `event_type`

**主类 `AlarmService`**：
- 生命周期：`start()` / `stop()`（启动 / 停止后台处理线程）
- 订阅：`subscribe(event_type, callback)`，支持 `created` / `resolved` / `updated`；队列满时回退同步处理
- 报警创建：`create_trap_alarm` / `create_door_block_alarm` / `create_door_cycle_alarm`
- 流转：`resolve_alarm` / `start_handle` / `close_alarm`
- 查询：`get_alarm` / `get_alarms` / `get_pending_alarms` / `get_active_alarms` / `get_stats` / `get_trend` / `check_alarm_exists`

### 5.4 [voice_service.py](../backend/services/voice_service.py) — 语音服务

**职责**：本地 TTS 播放与摄像机对讲语音外放分发服务，覆盖 pyttsx3、gTTS、Windows Speech、自定义 HTTP TTS 多种渲染路径。

**渲染器**：
- `DefaultCameraAudioRenderer`：用 Windows Speech 或 pyttsx3 渲染临时 WAV
- `CustomHttpSpeechRenderer`：通过用户配置的 HTTP TTS 端点渲染（支持 JSON / base64 / 二进制响应）

**主类 `VoiceService`**：
- 厂商识别：`CAMERA_VENDOR_MATRIX`（hikvision / dahua / ezviz）、`_resolve_camera_identity`、`_infer_camera_vendor_from_rtsp`
- 能力描述：`describe_delivery_capability`、`build_test_preflight`
- 播放：`speak` / `speak_preset` / `play_preset_result` / `speak_trap_alarm` / `speak_trap_reminder` / `speak_tip` / `speak_door_block` / `play_test_message`
- 摄像机外放：`_deliver_camera_audio`，通过 `_adapter_registry` 路由到 `HikvisionISAPITalkbackAdapter` 或 `BlockedCameraTalkbackAdapter`
- 预设消息：`PRESET_MESSAGES` / `get_preset_messages` / `add_preset_message` / `remove_preset_message`

### 5.5 [work_order_service.py](../backend/services/work_order_service.py) — 工单服务

**职责**：工单创建、分派、状态流转、超时催办与微信通知分发。

**常量**：
- `TIMEOUT_MINUTES_BY_STATUS`：`pending=10` / `notified=15` / `handling=30`
- `ALLOWED_STATUS_TRANSITIONS`：`pending → handling → resolved → closed`

**关键方法**：`create_work_order` / `get_work_order` / `get_work_orders` / `serialize_work_order`（含超时计算）/ `assign_work_order` / `transition_work_order` / `add_note` / `remind_work_order` / `run_overdue_reminders`（批量催办，含静默时段）

### 5.6 [camera_talkback.py](../backend/services/camera_talkback.py) — 摄像机对讲适配器

**职责**：摄像机对讲适配器抽象与具体实现，覆盖海康 ISAPI、大华 / 萤石阻断态。

| 类 | 说明 |
|----|------|
| `CameraTalkbackAdapter` | 抽象基类，定义 `describe(elevator)` 与 `deliver(request)` |
| `HikvisionISAPITalkbackAdapter` | 海康 ISAPI 对讲实现：DigestAuth 打开会话 → 优先 alaw/ulaw/pcm16le 负载投递 → 关闭会话；ReadTimeout 视为成功 |
| `BlockedCameraTalkbackAdapter` | 大华 NetSDK 与萤石云平台占位适配器，返回阻断状态 |
| `TalkbackRequest` / `TalkbackResult` | 请求 / 结果数据类 |
| `parse_rtsp_connection(rtsp_url, camera_ip, camera_port)` | 解析 RTSP URL 并生成候选 HTTP 端口列表 |

### 5.7 [live_preview_service.py](../backend/services/live_preview_service.py) — 实时预览流管理

**职责**：高帧率实时预览流管理，独立于 `ElevatorMonitor` 的检测节奏，供操作员观察。

| 类 | 说明 |
|----|------|
| `LivePreviewSettings` (frozen) | `target_fps` / `max_width` / `quality` / `idle_timeout_seconds` / capture 超时；`build()` 工厂方法 |
| `LivePreviewSource` | 单梯共享读取器：`acquire()` / `release()` / `stop()` / `wait_for_frame(last_marker, timeout)` / `get_status()`；内部 `_run` 线程：连接 RTSP（优先 tcp 后 udp）→ 读帧 → 更新 `_latest_frame` / `_frame_sequence`；空闲超时自动停止 |
| `LivePreviewManager` | 按电梯 ID 管理多个 `LivePreviewSource`：`get_source` / `stop_source` / `stop_all` / `get_status` |

### 5.8 [stream_probe_service.py](../backend/services/stream_probe_service.py) — RTSP 取流探针

**职责**：在不启动监控循环的前提下，对单路 RTSP 做短时取流探针（默认 2 秒超时）。

**主类 `StreamProbeService`**：
- `probe(elevator, *, timeout_seconds=2.0) -> dict`：返回 `{status, supported, connected, first_frame_available, elapsed_ms, frame_width, frame_height, summary, next_action}`
- 状态枚举：`stream_missing` / `unsupported_scheme` / `capture_not_open` / `frame_read_failed` / `first_frame_ok` / `probe_timeout` / `probe_exception`

### 5.9 [deployment_readiness.py](../backend/services/deployment_readiness.py) — 部署就绪评估

**职责**：试点部署前的非破坏性就绪评估。

**关键函数**：`build_deployment_readiness(*, system_config, voice_service, elevator_service, frontend_dist, field_docs) -> dict`

返回：`overall_status`（pass / warn / fail）、`blocking_count`、`warning_count`、`pass_count`、`checks` 列表、`elevator_summary`、`release_blocker_card`

检查项：`frontend_build` / `write_access` / `voice_runtime` / `voice_delivery` / `wechat_delivery` / `offline_external_dependencies` / `field_docs` / `elevator_inventory`

### 5.10 其他服务一览

| 文件 | 职责 |
|------|------|
| [audit_service.py](../backend/services/audit_service.py) | 基于 JSON Lines 文件（`audit.log`）的审计事件追加与查询，含动作中文别名 |
| [auth_service.py](../backend/services/auth_service.py) | 基于共享 `operator_token` 的最小化认证辅助；`require_write_access` FastAPI 依赖 |
| [alarm_evidence_service.py](../backend/services/alarm_evidence_service.py) | 报警快照与证据帧捕获的边界服务 |
| [camera_delivery_service.py](../backend/services/camera_delivery_service.py) | 摄像机侧语音投递边界服务 |
| [voice_runtime_service.py](../backend/services/voice_runtime_service.py) | 本地 TTS 运行时生命周期的边界服务 |
| [wechat_push_service.py](../backend/services/wechat_push_service.py) | 微信模板消息推送服务（当前为占位实现，返回失败与阻断原因） |
| [monitor_lifecycle_service.py](../backend/services/monitor_lifecycle_service.py) | 监控启停编排边界服务 |
| [monitor_diagnostics_service.py](../backend/services/monitor_diagnostics_service.py) | 监控诊断边界服务 |
| [rust_monitor_engine_adapter.py](../backend/services/rust_monitor_engine_adapter.py) | Rust 监控引擎自检适配器（带 30 秒缓存） |
| [elevator_lifecycle_service.py](../backend/services/elevator_lifecycle_service.py) | 电梯全生命周期业务服务（建档 / 调试 / 投运 / 维保 / 年检 / 异常 / 停用 / 报废） |
| [camera_capability_service.py](../backend/services/camera_capability_service.py) | 摄像机能力描述服务 |
| [validation_workbench_service.py](../backend/services/validation_workbench_service.py) | 验收清单工作台服务 |
| [alarm_evidence_package_service.py](../backend/services/alarm_evidence_package_service.py) | 报警证据包打包服务 |

---

## 6. 后端 API 层（backend/api）

### 6.1 路由概览

所有路由通过 `app.include_router()` 注册，前缀统一为 `/api`（除 WebSocket 在 `/ws`）。

| 路由模块 | 前缀 | 主要职责 |
|----------|------|----------|
| [elevators.py](../backend/api/elevators.py) | `/api/elevators` | 电梯 CRUD、监控启停、快照 / MJPEG 流、自动校准 |
| [alarms.py](../backend/api/alarms.py) | `/api/alarms` | 报警查询、流转、证据包导出 |
| [monitoring.py](../backend/api/monitoring.py) | `/ws` | WebSocket 实时监控与报警推送 |
| [config.py](../backend/api/config.py) | `/api/config` | 系统配置 + AI 视觉 / Rust 引擎 / 语音自检 |
| [auth.py](../backend/api/auth.py) | `/api/auth` | 认证状态与登录登出 |
| [audit.py](../backend/api/audit.py) | `/api/audit` | 审计日志查询 |
| [assignees.py](../backend/api/assignees.py) | `/api/assignees` | 责任人管理 |
| [work_orders.py](../backend/api/work_orders.py) | `/api/work-orders` | 工单查询与流转 |
| [elevator_lifecycle.py](../backend/api/elevator_lifecycle.py) | `/api/elevator-lifecycle` | 生命周期事件管理 |
| [wechat.py](../backend/api/wechat.py) | `/api/wechat` | 微信推送状态与测试 |
| [validation.py](../backend/api/validation.py) | `/api/validation` | 验收清单工作台 |

### 6.2 关键端点列表

#### 电梯管理
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/elevators` | 列出全部电梯 |
| GET | `/api/elevators/status` | 批量状态摘要 |
| GET | `/api/elevators/{id}` | 电梯详情 |
| POST | `/api/elevators` | 新建电梯（写权限） |
| PUT | `/api/elevators/{id}` | 更新电梯 |
| DELETE | `/api/elevators/{id}` | 软删除 |
| POST | `/api/elevators/{id}/start` | 启动监控 |
| POST | `/api/elevators/{id}/stop` | 停止监控 |
| POST | `/api/elevators/{id}/restart` | 重启监控 |
| GET | `/api/elevators/{id}/snapshot` | JPEG 单帧快照 |
| GET | `/api/elevators/{id}/preview.mjpg` | MJPEG 预览流 |
| GET | `/api/elevators/{id}/live.mjpg` | 高帧率 MJPEG 直播 |
| POST | `/api/elevators/{id}/calibrate` | 自动校准 |
| POST | `/api/elevators/{id}/door-baseline/confirm` | 确认门基线 |

#### 报警管理
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/alarms` | 报警列表（多维过滤） |
| GET | `/api/alarms/pending` | 待处理报警 |
| GET | `/api/alarms/stats` | 报警统计 |
| GET | `/api/alarms/trend` | 报警趋势（按日分桶） |
| GET | `/api/alarms/{id}` | 报警详情 |
| GET | `/api/alarms/{id}/evidence-package.zip` | 证据包导出 |
| POST | `/api/alarms/{id}/start-handle` | 开始处理（写权限） |
| POST | `/api/alarms/{id}/resolve` | 解决报警 |
| POST | `/api/alarms/{id}/close` | 关闭报警 |

#### 工单管理
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/work-orders` | 工单列表 |
| GET | `/api/work-orders/{id}` | 工单详情 |
| POST | `/api/work-orders/{id}/assign` | 派单 |
| POST | `/api/work-orders/{id}/status` | 状态流转 |
| POST | `/api/work-orders/{id}/notes` | 追加备注 |
| POST | `/api/work-orders/{id}/remind` | 重新催办 |

#### 系统配置与自检
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/config` | 读取配置 |
| PUT | `/api/config` | 更新配置（写权限） |
| GET | `/api/config/ai-vision/preflight` | AI 视觉预检 |
| GET | `/api/config/rust-engine/preflight` | Rust 引擎自检 |
| POST | `/api/config/rust-engine/channels/{id}/probe` | 单通道取流探针 |
| GET | `/api/config/voice/preflight` | 语音预检 |
| POST | `/api/config/voice/test` | 语音测试 |

#### 系统状态
| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 健康检查 |
| GET | `/api/system/health` | 轻量 API 健康探针 |
| GET | `/api/system/status` | 系统状态 |
| GET | `/api/system/deployment-readiness` | 部署就绪评估 |

#### WebSocket
| 路径 | 说明 |
|------|------|
| `/ws/monitor/{elevator_id}` | 单梯实时监控（推送 status / stats / frame / alarm） |
| `/ws/alarms` | 报警广播通道（支持 ping/pong 心跳） |

### 6.3 ConnectionManager

[monitoring.py](../backend/api/monitoring.py) 中的 `ConnectionManager` 管理 WebSocket 连接池：
- `connect_monitor` / `disconnect_monitor` / `send_to_elevator`
- `connect_alarm` / `disconnect_alarm` / `broadcast_alarm`
- 模块级辅助函数：`push_elevator_status` / `push_alarm` / `push_stats` / `get_connection_info`

---

## 7. 数据模型层（backend/models）

所有模型统一使用 `@dataclass`，并通过 `to_dict` / `from_dict` / `to_json` / `from_json` 实现序列化。枚举继承 `str, Enum` 以便直接 JSON 序列化。

### 7.1 [config.py](../backend/models/config.py) — SystemConfig

聚合所有运行时可调参数：服务器、数据库、视频流、报警、语音（TTS）、推送、微信、日志、前端、认证、默认时间阈值、默认检测阈值、AI 视觉配置。

关键方法：`to_dict()` / `from_dict(data)` / `to_json()` / `from_json(json_str)` / `save(filepath)` / `load(filepath)`

### 7.2 [elevator.py](../backend/models/elevator.py) — 电梯聚合根

**枚举**：
- `ElevatorStateEnum`：`ONLINE` / `OFFLINE` / `RUNNING` / `IDLE` / `SUSPECT` / `ALARM` / `DOOR_OPEN` / `MAINTENANCE`
- `ElevatorModel`：`PASSENGER` / `CARGO` / `HOME` / `ESCALATOR`

**数据类**：
- `ROIPosition`：ROI 几何（`x` / `y` / `width` / `height` / `type` / `name` / `frame_width` / `frame_height`）
- `ElevatorConfig`：检测配置（`suspect_threshold` / `tip_notification_time` / `door_block_time` / `door_variance_threshold` / `flow_threshold` / `consecutive_frames` / `door_cycle_*` 等）
- `ElevatorCalibration`：标定快照 + 门基线验证状态（`mode` / `completed_at` / `sample_count` / `door_baseline_status` / `door_baseline_pending_items` 等）
  - `ensure_door_baseline_reference(*, config=None, door_roi=None)`
  - `confirm_door_baseline(*, config=None, door_roi=None, note="", verified_at=None)`
  - `mark_door_baseline_pending(pending_items)`
- `Elevator`：聚合根，包含 `id` / `name` / `location` / `building` / `floor` / `model` / `camera_ip` / `camera_port` / `camera_vendor` / `rtsp_url` / `assignee_id` / `state` / `config` / `last_calibration` / `rois` 等
  - `update_state(new_state)` / `get_roi(roi_type)` / `add_roi(roi)` / `remove_roi(roi_type)`
  - `get_display_name()`（拼接 `building-floor-name`）/ `is_online()` / `is_alarming()`

### 7.3 [alarm.py](../backend/models/alarm.py) — 报警模型

**枚举**：
- `AlarmType`：`TRAP` / `DOOR_BLOCK` / `DOOR_CYCLE` / `OFFLINE` / `TEMPERATURE` / `SPEED` / `OTHER`
- `AlarmLevel`：`INFO` / `WARNING` / `CRITICAL` / `EMERGENCY`
- `AlarmStatus`：`PENDING` / `HANDLING` / `RESOLVED` / `CLOSED`

**工厂函数**：
- `create_trap_alarm(elevator) -> Alarm`：困人报警（EMERGENCY）
- `create_door_block_alarm(elevator) -> Alarm`：挡门报警（WARNING）
- `create_door_cycle_alarm(elevator, cycle_count=None) -> Alarm`：反复开关门报警

### 7.4 其他模型

| 文件 | 主要内容 |
|------|----------|
| [work_order.py](../backend/models/work_order.py) | `WorkOrderStatus`（PENDING/NOTIFIED/HANDLING/RESOLVED/CLOSED）、`WorkOrderMessageStatus`、`WorkOrder` 数据类、`normalize_work_order_status` |
| [assignee.py](../backend/models/assignee.py) | `Assignee` 责任人数据类（`name` / `phone` / `wechat_openid` / `is_active`） |
| [elevator_lifecycle.py](../backend/models/elevator_lifecycle.py) | `ElevatorLifecycleStage`（ONBOARDING/CALIBRATION/OPERATION/MAINTENANCE/INSPECTION/INCIDENT/SUSPENDED/RETIRED）、`ElevatorLifecycleStatus`（PLANNED/PENDING/IN_PROGRESS/COMPLETED/CANCELLED）、`ElevatorLifecycleEvent` 数据类 |

---

## 8. 仓储层（backend/repositories）

仓储层为薄封装，仅作为领域层与数据库实现之间的解耦边界，不包含业务逻辑。所有方法委托给注入的 `db` 对象。

| 仓储类 | 主要方法 |
|--------|----------|
| `AlarmRepository` | `save` / `get` / `list(**filters)` / `pending` / `update_status` / `stats(days=30)` / `trend(days=7, **filters)` |
| `ElevatorRepository` | `save` / `get` / `list(active_only=True)` / `update_state` / `delete` |
| `WorkOrderRepository` | `save` / `get` / `list(**filters)` |
| `AssigneeRepository` | `create(**fields)` / `save` / `get` / `list(active_only=False)` |

---

## 9. 运行时上下文与入口（backend/runtime_context、main）

### 9.1 [runtime_context.py](../backend/runtime_context.py)

**职责**：以 `RuntimeContext` dataclass 聚合所有服务实例，绑定到 `app.state.runtime`，避免全局变量。

```python
@dataclass
class RuntimeContext:
    system_config: object | None = None
    db_service: object | None = None
    alarm_service: object | None = None
    voice_service: object | None = None
    elevator_service: object | None = None
    runtime_root: Path | None = None
    resource_root: Path | None = None
    config_path: Path | None = None
    frontend_dist: Path | None = None
    work_order_service: object | None = None
    elevator_lifecycle_service: object | None = None
```

**关键函数**：
- `bind_runtime(app, runtime)`：绑定到 `app.state.runtime`
- `bind_fallback_runtime(runtime)`：设置全局回退（用于无法访问 app 的场景）
- `get_runtime_optional(target)`：优先从 `app.state` 取，回退到全局
- `get_runtime(request)`：取或抛异常
- `set_runtime_component(name, value)`：单组件热替换
- `schedule_async_callback(loop, coroutine_factory, *args, **kwargs)`：从同步线程安全调度异步任务到事件循环

### 9.2 [main.py](../backend/main.py) — FastAPI 入口

**启动流程**（`lifespan` 上下文管理器）：
1. 加载 `SystemConfig`（`config/system.json`）
2. 初始化 `DatabaseService`（WAL 模式）
3. 启动 `AlarmService`（后台处理线程）
4. 启动 `VoiceService`（按配置选择引擎）
5. 初始化 `ElevatorService` + `ElevatorLifecycleService`
6. 注册事件回调：`on_alarm_created`（语音播放 + WebSocket 推送）、`on_stats_published`、`on_notification_published`（tip 提示音）
7. 绑定 `RuntimeContext` 到 `app.state`
8. 启动工单自动催办定时任务（`run_work_order_auto_reminders`）
9. 加载已存在电梯列表

**关闭流程**：停止催办任务 → `elevator_service.shutdown()` → `alarm_service.stop()` → `voice_service.stop()`

**路由注册**：11 个 router + 静态资源挂载（`/assets`、`/static`）+ SPA fallback

**环境变量**：
- `ELEVATOR_MONITOR_RESOURCE_ROOT`：资源根目录
- `ELEVATOR_MONITOR_RUNTIME_ROOT`：运行时根目录（数据库、日志）
- `ELEVATOR_MONITOR_CONFIG_PATH`：配置文件路径
- `ELEVATOR_MONITOR_FRONTEND_DIST`：前端构建产物目录
- `ELEVATOR_MONITOR_CORS_ORIGINS`：额外 CORS 源（逗号分隔）
- `HOST` / `PORT`：覆盖配置中的主机端口

---

## 10. 工具层（backend/utils）

### 10.1 [opencv_compat.py](../backend/utils/opencv_compat.py) — OpenCV 跨版本兼容

**职责**：把视频 I/O 与 DNN 模型加载的 OpenCV 4.x / 5.x 差异封装在统一接口后。

**关键数据类**：
- `CaptureSettings` (frozen)：`open_timeout_msec=3000` / `read_timeout_msec=1000` / `buffer_size=1`；`build()` 工厂方法
- `CaptureAttempt` (frozen)：`backend: Optional[int]` / `ffmpeg_options: str`

**关键函数**：
- `build_capture_attempts(url, *, vendor_hint="") -> list[CaptureAttempt]`：按 URL 协议与厂商生成 FFmpeg 选项组合；RTSP 默认 `rtsp_transport;tcp`，ezviz/hikvision/dahua 追加 UDP 尝试
- `normalize_capture_vendor_hint(url, *, explicit_vendor="") -> str`：识别 `ezviz` / `hikvision` / `dahua` / `unknown`
- `create_video_capture(url, *, settings=None, backend=None, ffmpeg_options="")`：临时设置 `OPENCV_FFMPEG_CAPTURE_OPTIONS` 环境变量后创建 `cv2.VideoCapture`
- `apply_capture_tuning(capture, settings)`：应用 buffer 与超时属性
- `load_onnx_net(model_path, *, engine="auto")`：临时设置 `OPENCV_FORCE_DNN_ENGINE` 后调用 `cv2.dnn.readNetFromONNX`
- `normalize_dnn_engine(engine) -> str`：归一化引擎别名（`classic`/`legacy`/`opencv4`→1、`new`/`opencv5`→2、`auto`→3、`ort`/`onnxruntime`→4）
- `get_opencv_runtime_info() -> dict`：返回版本与 DNN 引擎环境

### 10.2 [rate_limited_log.py](../backend/utils/rate_limited_log.py) — 限频日志

**职责**：针对运行时高频循环（如视频帧处理）中重复噪声日志进行按 key 的时间窗口节流。

**主类 `RateLimitedPrinter`**：
- `print(key: str, message: str, *, interval_seconds: float = 30.0) -> None`
- 首次 key 直接打印；窗口内重复累加 `suppressed_count`；超窗口后打印并追加 `(suppressed N repeats)`

### 10.3 [elevator_directory.py](../backend/utils/elevator_directory.py) — 楼栋标签归一化

**职责**：把多种楼栋标签写法（中文数字、不同后缀）统一为标准格式。

**关键函数**：`normalize_building_label(value: str = "") -> str`
- 输入：`一栋` / `一号楼` / `二幢` / `三楼` / `四座`
- 输出：`1栋` / `2栋` / `3栋` / `4座`
- 正则：`([A-Za-z0-9一二两三四五六七八九十]+)\s*(?:号)?\s*(栋|幢|楼|座)`
- 中文数字解析：`_parse_chinese_number`（支持 `十`、`十几`、`几十几`、单字）

---

## 11. 前端架构（frontend）

### 11.1 技术栈与入口

- **框架**：Vue 3 (Composition API, `<script setup>`)
- **状态管理**：Pinia（setup store 模式）
- **路由**：Vue Router 4（懒加载 + 按需 CSS + 写操作守卫）
- **UI**：Element Plus（按需引入组件与样式，中文化）
- **HTTP**：Axios（请求 / 响应拦截器，操作令牌注入）
- **实时通信**：WebSocket（告警推送 + 单梯监控会话）
- **构建**：Vite 8（开发代理 + 后端熔断 + chunk 拆分）
- **测试**：Vitest 4

### 11.2 [main.js](../frontend/src/main.js)

Vue 应用入口：
- 显式注册约 30 个 Element Plus 组件
- 注册 14 个常用图标作为全局组件
- 按需引入每个组件的 CSS
- 注册 `v-loading` 指令
- 使用 `createPinia()` / `router` / `provideGlobalConfig({ locale: zhCn })`
- 引入全局样式 `styles/global.css` 和 `styles/easyaiot-theme.css`

### 11.3 [App.vue](../frontend/src/App.vue) — 根组件

**三种布局模式**：
1. `hideShell`：登录页（独立路由）
2. `visualMode: 'screen'`：Dashboard 大屏（ScreenFrame 包裹）
3. 默认管理后台 Shell：侧边栏 + 导航 + 顶栏 + 内容区

**全局能力**：
- `useAlarmSocket`：收到 `new_alarm` 弹窗 + 刷新告警列表
- `getBackendConnectionState`：后端连接状态
- `buildDeploymentGate`：部署门禁
- 顶栏状态聚合：后端连接 / 系统运行 / 实时链路 / 交付门禁 / 认证状态
- 全局告警弹窗、紧凑模式、快捷搜索、移动端导航抽屉、全屏切换、后端不可用横幅、微信配置引导

### 11.4 [router/index.js](../frontend/src/router/index.js)

**路由表**：
| 路径 | 组件 | 元信息 |
|------|------|--------|
| `/login` | Login | `hideShell` |
| `/` | DashboardScreen | `visualMode: 'screen'` |
| `/elevators` | ElevatorList | — |
| `/elevators/:id` | ElevatorDetail | — |
| `/elevators/:id/config` | ElevatorConfig | `requiresWriteAccess` |
| `/alarms` | AlarmList | — |
| `/assignees` | AssigneeList | `requiresWriteAccess` |
| `/work-orders` | WorkOrderList | `requiresWriteAccess` |
| `/lifecycle` | LifecycleManagement | `requiresWriteAccess` |
| `/audit` | AuditLog | — |
| `/settings` | Settings | `requiresWriteAccess` |

**关键机制**：
- `withElementPlusStyles`：组件懒加载同时按需加载对应 Element Plus CSS
- `elementPlusCssLoaders` / `elementPlusStyleGroups` / `elementPlusCssPromises`：CSS 分组与缓存
- `getSafeRedirectTarget`：防开放重定向（要求以 `/` 开头且非 `//`）
- `router.beforeEach`：必要时刷新 auth 状态；写操作未授权跳转 `/login?redirect=...`

### 11.5 状态管理 Stores

| Store | 职责 | 关键方法 |
|-------|------|----------|
| [auth.js](../frontend/src/stores/auth.js) | 鉴权状态、登录登出 | `login` / `logout` / `refreshStatus` / `handleUnauthorized`；5 秒缓存 |
| [elevator.js](../frontend/src/stores/elevator.js) | 电梯数据、监控诊断 | `fetchElevators` / `startMonitor` / `stopMonitor` / `fetchMonitorDiagnosticsBatch` / `syncElevatorOnlineStateFromDiagnostics`；请求去重 + 竞态保护 |
| [alarm.js](../frontend/src/stores/alarm.js) | 告警数据、处理流程 | `fetchAlarms` / `fetchPendingAlarms` / `fetchStats` / `fetchTrend` / `startHandle` / `resolveAlarm` / `closeAlarm` / `addAlarm` |
| [workOrder.js](../frontend/src/stores/workOrder.js) | 工单管理、分派、催办 | `fetchWorkOrders` / `assignWorkOrder` / `updateWorkOrderStatus` / `addWorkOrderNote` / `remindWorkOrder`；`buildRequestKey` 去重 |
| [assignee.js](../frontend/src/stores/assignee.js) | 责任人档案 | `fetchAssignees` / `createAssignee` / `updateAssignee` / `getAssigneeName` |
| [elevatorLifecycle.js](../frontend/src/stores/elevatorLifecycle.js) | 生命周期事件 | `fetchOverview` / `fetchDetail` / `createEvent` / `updateEvent` / `deleteEvent`；`summary` / `riskQueue` |

### 11.6 Composables

| Composable | 职责 |
|------------|------|
| [useAlarmSocket.js](../frontend/src/composables/useAlarmSocket.js) | 报警 WebSocket 连接管理；路径 `/ws/alarms`；15 秒心跳；generation 并发控制 |
| [useMonitorSession.js](../frontend/src/composables/useMonitorSession.js) | 单梯监控 WebSocket 会话；路径 `/ws/monitor/{elevatorId}`；1500ms 重连；受 `visibilityState` 控制 |
| [useRoiCanvas.js](../frontend/src/composables/useRoiCanvas.js) | ROI 标定区域绘制；鼠标绘制矩形（>10px）；缩放坐标转换；类型颜色区分 |

### 11.7 视图页面

| 视图 | 职责 |
|------|------|
| [Dashboard.vue](../frontend/src/views/Dashboard.vue) | 监控大屏：统计卡片、工单态势、电梯卡片网格；5 秒轮询；快照退避机制 |
| [DashboardScreen.vue](../frontend/src/views/DashboardScreen.vue) | 大屏模式包装 |
| [ElevatorList.vue](../frontend/src/views/ElevatorList.vue) | 设备管理列表、添加电梯、绑定责任人；接入进度展示 |
| [ElevatorDetail.vue](../frontend/src/views/ElevatorDetail.vue) | 单梯实时监控详情：实时视频流、诊断展示、抓拍下载、JSON 导出；Stats 2 秒轮询 |
| [ElevatorConfig.vue](../frontend/src/views/ElevatorConfig.vue) | 单梯参数配置、ROI 标定、自动校准、门基线确认 |
| [AlarmList.vue](../frontend/src/views/AlarmList.vue) | 报警中心：趋势分析、证据下载、详情对话框、处理操作；路由同步 |
| [WorkOrderList.vue](../frontend/src/views/WorkOrderList.vue) | 工单处置中心：分派、催办、状态流转、详情 Drawer、时间线 |
| [Settings.vue](../frontend/src/views/Settings.vue) | 系统配置中心（多 Tab）：basic/security/alarm/wechat/voice/detection/engine/ai/about；含 AI 视觉自检、Rust 引擎自检、语音测试 |
| [Login.vue](../frontend/src/views/Login.vue) | 写入授权登录页；安全重定向 |
| [AssigneeList.vue](../frontend/src/views/AssigneeList.vue) | 责任人档案管理：新增 / 编辑、接收标识完整度检查、待补队列 |
| [AuditLog.vue](../frontend/src/views/AuditLog.vue) | 审计日志检索：多维筛选、业务流向、工单时间线分组 |
| [LifecycleManagement.vue](../frontend/src/views/LifecycleManagement.vue) | 生命周期台账：风险队列、详情 Drawer、事件 CRUD |

### 11.8 公共组件

| 组件 | 用途 |
|------|------|
| `AdminPageHeader.vue` | 管理后台页面头部（标题 + eyebrow + 操作插槽） |
| `AdminStatStrip.vue` | 管理后台统计条（多卡片指标展示） |
| `AlarmDialog.vue` | 全局告警弹窗（App.vue 集成） |
| `MetricTile.vue` | 指标瓦片（Dashboard 单项指标） |
| `MonitorActionList.vue` | 监控操作列表（ElevatorDetail 操作记录） |
| `MonitorHealthCard.vue` | 监控健康度卡片（Dashboard 单梯健康展示） |
| `ScreenFrame.vue` | 大屏边框（Dashboard 屏幕框架） |
| `StatusPill.vue` | 状态徽章（tone 着色：green/amber/red/blue） |
| `TechPanel.vue` | 技术面板（数据可视化容器） |

### 11.9 工具函数（utils）

`utils/` 目录共 60+ 个文件，按职能分组：

| 分组 | 文件 |
|------|------|
| 请求与导航 | `api.js` / `backendConnection.js` / `appNavigation.js` / `operatorSession.js` / `calibrationApi.js` |
| 告警相关 | `alarmEvidence.js` / `alarmFilters.js` / `alarmTrend.js` / `voiceDelivery.js` |
| 电梯与配置 | `elevatorConfigPayload.js` / `elevatorOnboarding.js` / `elevatorLifecycle.js` / `deviceDirectory.js` / `detectionConfigLimits.js` / `calibrationSummary.js` / `monitorDiagnostics.js` / `monitorRecovery.js` / `fieldEvidence.js` |
| Dashboard 与可视化 | `dashboardRefresh.js` / `dashboardSnapshot.js` / `dashboardTopology.js` / `dashboardVisuals.js` / `metricIcons.js` |
| 工单相关 | `workOrderFollowup.js` / `workOrderGuidance.js` / `workOrderReminderConfig.js` / `workOrderStatus.js` |
| 部署与自检 | `aiVisionPreflight.js` / `rustEnginePreflight.js` / `deploymentGate.js` |
| 审计与日志 | `auditLog.js` / `readFallbackNotice.js` |
| 通用工具 | `chineseDisplay.js` / `fileDownload.js` / `filterDateRange.js` / `realtimeLinkStatus.js` / `voiceTestFeedback.js` / `assigneeForm.js` / `wechatStatus.js` |

### 11.10 [vite.config.js](../frontend/vite.config.js)

**关键配置**：
- 开发服务器端口 3000
- 代理 `/api` 到 `http://127.0.0.1:8000`，`/ws` 到 `ws://127.0.0.1:8000`
- `BACKEND_PROXY_BACKOFF_MS = 5_000`：后端不可用时熔断 5 秒
- `backendUnavailableGuardPlugin`：在后端不可用时直接返回 503 + Retry-After
- `manualChunks`：element-plus / pinia / vue-router / axios / vue-core 拆分为独立 chunk

---

## 12. 配置文件

### 12.1 [config/system.json](../config/system.json)

系统配置文件，包含以下分组：

| 分组 | 关键字段 | 默认值 |
|------|----------|--------|
| 服务器 | `host` / `port` / `debug` | `0.0.0.0` / `8000` / `false` |
| 数据库 | `db_path` | `./data/elevator.db` |
| 视频流 | `stream_buffer_size` / `stream_timeout` / `live_preview_*` | `1` / `30` / ... |
| 报警 | `alarm_cooldown` / `work_order_auto_reminder_*` | `120` / ... |
| 语音 | `enable_voice` / `tts_enabled` / `tts_engine` / `tts_provider` / `custom_tts_*` / `voice_volume` | `true` / `false` / `pyttsx3` / ... |
| 推送 | `push_webhook` / `push_enabled` / `wechat_*` | — |
| 日志 | `log_level` / `log_path` / `log_max_size` | `INFO` / `./logs` / `100` |
| 前端 | `frontend_port` / `cors_origins` | `3000` / `""` |
| 认证 | `auth_enabled` / `operator_token` | `false` / `""` |
| 默认阈值 | `default_suspect_threshold` / `default_tip_time` / `default_door_block_time` / `default_door_stable_time` / `default_door_variance` / `default_flow_threshold` / `default_consecutive_frames` | `90` / `20` / `60` / `3` / `500.0` / `0.5` / `5` |
| AI 视觉 | `ai_vision_enabled` / `ai_vision_backend` / `ai_vision_model_path` / `ai_vision_input_size` / `ai_vision_confidence_threshold` / `ai_vision_nms_threshold` / `ai_vision_min_interval_seconds` / `ai_vision_trigger_mode` / `ai_vision_person_confirm_threshold` / `ai_vision_dnn_engine` | `false` / `opencv_dnn_onnx` / `""` / `320` / `0.35` / `0.45` / `1.0` / `candidate` / `0.55` / `auto` |

### 12.2 其他配置文件

| 文件 | 用途 |
|------|------|
| [data/validation/default.json](../data/validation/default.json) | 验收清单默认模板 |
| [data/validation/manifest.example.json](../data/validation/manifest.example.json) | 验收清单 manifest 示例 |
| [elevator_backend.spec](../elevator_backend.spec) | PyInstaller 打包配置（收集 fastapi / uvicorn / pydantic / starlette） |
| [frontend/vite.config.js](../frontend/vite.config.js) | Vite 构建配置 |
| [frontend/package.json](../frontend/package.json) | 前端依赖清单 |

---

## 13. 依赖关系总览

### 13.1 后端依赖（推断自代码）

| 依赖 | 用途 |
|------|------|
| `fastapi` | Web 框架 |
| `uvicorn` | ASGI 服务器 |
| `pydantic` | 数据校验（请求 / 响应模型） |
| `starlette` | ASGI 工具集（WebSocket、静态文件） |
| `cv2` (opencv-python) | 视频 I/O、图像处理、DNN 推理 |
| `numpy` | 数值计算 |
| `requests` | HTTP 客户端（自定义 TTS、海康 ISAPI） |
| `pyttsx3` | 本地 TTS（跨平台） |
| `gtts` | Google TTS（在线） |
| `ultralytics` | YOLO 模型推理（可选） |
| `python-multipart` | FastAPI 文件上传 |
| `aiofiles` | 异步文件 I/O |

### 13.2 前端依赖（来自 package.json）

| 依赖 | 版本 | 用途 |
|------|------|------|
| `vue` | ^3.5.35 | 框架 |
| `vue-router` | ^4.2.4 | 路由 |
| `pinia` | ^2.1.6 | 状态管理 |
| `element-plus` | ^2.14.1 | UI 库 |
| `@element-plus/icons-vue` | ^2.1.0 | 图标 |
| `axios` | ^1.18.1 | HTTP 客户端 |
| `vite` | ^8.1.3 | 构建（dev） |
| `@vitejs/plugin-vue` | ^6.0.7 | Vue 插件（dev） |
| `vitest` | ^4.1.9 | 测试（dev） |

### 13.3 模块内依赖关系

```
main.py
  ├─ runtime_context.RuntimeContext
  ├─ services.database.DatabaseService
  ├─ services.alarm_service.AlarmService
  ├─ services.voice_service.VoiceService
  ├─ services.elevator_service.ElevatorService
  │    ├─ services.monitor_lifecycle_service.MonitorLifecycleService
  │    ├─ services.monitor_diagnostics_service.MonitorDiagnosticsService
  │    ├─ services.alarm_evidence_service.AlarmEvidenceService
  │    ├─ services.live_preview_service.LivePreviewManager
  │    ├─ services.rust_monitor_engine_adapter.RustMonitorEngineAdapter
  │    └─ services.work_order_service.WorkOrderService
  │         └─ services.wechat_push_service.WeChatPushService
  └─ services.elevator_lifecycle_service.ElevatorLifecycleService

core.elevator_monitor.ElevatorMonitor
  ├─ core.state_machine.StateMachine
  ├─ core.door_detector.AdaptiveDoorDetector
  ├─ core.motion_detector.MotionDetector
  ├─ core.occupancy_detector.OccupancyDetector
  ├─ core.ai_vision_detector.AIVisionDetector
  ├─ core.roi_manager.ROIManager
  └─ utils.opencv_compat (create_video_capture 等)

api.* (路由)
  └─ 通过 runtime_context 获取服务实例
       └─ repositories.* (仓储)
            └─ services.database.DatabaseService (SQLite)
```

---

## 14. 数据流与核心链路

### 14.1 检测与报警链路

```
RTSP 摄像机
   │
   ▼
ElevatorMonitor._process_loop()
   │  读帧 + 动态采样（按状态调整 FPS）
   ▼
ElevatorMonitor._process_frame(frame)
   │
   ├─ DoorDetector.detect()        → is_door_open, door_variance
   ├─ MotionDetector.detect()      → is_moving, motion_stats
   │    ├─ detect_optical_flow()   → flow_mag, flow_angle
   │    └─ detect_frame_diff()     → diff_ratio
   ├─ OccupancyDetector.update()   → occupancy_score
   ├─ AIVisionDetector.update()    → ai_score（异步复核）
   ├─ _fuse_motion_signal()        → 融合光流+帧差+楼层显示
   ├─ _should_suppress_door_block()→ 挡门抑制判定
   │
   ▼
StateMachine.process_frame()
   │  按 IDLE/RUNNING/SUSPECT/ALARM 分支推进
   │  触发 on_alarm / on_door_block / on_door_cycle / on_notification
   ▼
ElevatorMonitor._emit("on_alarm", context)
   │  回调在同步线程中触发
   ▼
ElevatorService._handle_alarm(context)
   │  schedule_async_callback 桥接到事件循环
   ▼
AlarmService.create_trap_alarm(elevator)
   │  创建 Alarm + 入队
   ▼
异步处理队列
   ├─ main.on_alarm_created()
   │    ├─ VoiceService.play_preset_result("trap_warning")  → 语音安抚
   │    └─ push_alarm(event.alarm.to_dict())                 → WebSocket 广播
   ├─ ElevatorService._process_alarm_post_job()
   │    ├─ _save_alarm_snapshot()                            → 快照图
   │    ├─ _save_alarm_evidence_frame()                      → 证据帧
   │    └─ WorkOrderService.create_work_order()              → 自动建单
   │         └─ WeChatPushService.send_work_order_notification() → 微信通知
   └─ AlarmService._notify("created", callback)
```

### 14.2 实时监控链路（前端）

```
Dashboard.vue
   │  5 秒轮询
   ▼
fetchMonitorDiagnosticsBatch()
   │  GET /api/elevators/status
   ▼
useElevatorStore.syncElevatorOnlineStateFromDiagnostics()
   │
   ▼
ElevatorDetail.vue
   │  进入详情页
   ▼
useMonitorSession (WebSocket /ws/monitor/{id})
   │  接收 status / stats / frame / alarm
   ▼
Stats 2 秒轮询 + warmup 2 秒
   │  GET /api/elevators/{id}/stats
   ▼
实时视频流
   │  GET /api/elevators/{id}/live.mjpg 或 /preview.mjpg
```

### 14.3 报警推送链路（前端）

```
后端 WebSocket /ws/alarms
   │  推送 new_alarm 消息
   ▼
useAlarmSocket (App.vue)
   │  onAlarm 回调
   ▼
useAlarmStore.addAlarm(alarm)
   │
   ├─ AlarmDialog 弹窗显示
   └─ fetchAlarms() 刷新列表
       ▼
AlarmList.vue
   │  处理操作
   ▼
start_handle / resolve / close
   │  POST /api/alarms/{id}/*
```

### 14.4 工单闭环链路

```
报警创建
   ▼
ElevatorService._process_alarm_post_job()
   │  自动建单
   ▼
WorkOrderService.create_work_order()
   │  status=PENDING
   ▼
前端 WorkOrderList.vue
   │  分派
   ▼
assign_work_order(assignee_id)
   │  POST /api/work-orders/{id}/assign
   ▼
WeChatPushService.send_work_order_notification()
   │  status=NOTIFIED
   ▼
定时任务 run_overdue_reminders()
   │  超时催办（pending=10min, notified=15min, handling=30min）
   │  含静默时段检查
   ▼
transition_work_order(status)
   │  pending → handling → resolved → closed
   ▼
audit_service.append_audit_event()  → 审计日志
```

### 14.5 配置热重载链路

```
前端 Settings.vue
   │  PUT /api/config
   ▼
api/config.py
   │  persist_runtime_config()  → 持久化到 system.json
   ├─ _reload_runtime_voice_service()  → 热重载语音服务
   ├─ ElevatorService.apply_system_config_to_monitors()
   │    └─ ElevatorMonitor.apply_system_settings()  → 应用 AI 视觉参数
   └─ audit_service.append_audit_event()  → 审计
```

### 14.6 单梯配置链路

```
前端 ElevatorConfig.vue
   │  ROI 标定 + 参数调整
   ▼
PUT /api/elevators/{id}
   │  buildElevatorConfigUpdatePayload()
   ▼
api/elevators.py
   │  ElevatorService.update_elevator()
   ▼
ElevatorMonitor.apply_elevator_settings(elevator_record)
   │  仅更新阈值，保留 trap_timer / last_alarm_time
   ├─ state_machine.config = self.config.to_state_config()
   ├─ 重建 door_detector / motion_detector / occupancy_detector / ai_vision_detector
   └─ roi_manager.clear() + 重新加载 ROI
```

---

## 15. 项目运行方式

### 15.1 环境要求

- Python 3.9+
- Node.js 16+
- 网络摄像机（支持 RTSP 协议）

### 15.2 开发模式

#### 后端启动

```bash
cd 电梯监控系统
pip install -r requirements.txt  # 若不存在，按 13.1 节推断依赖
python -m backend.main
# 或
cd backend
python main.py
```

服务将在 `http://localhost:8000` 启动。

#### 前端启动

```bash
cd frontend
npm install
npm run dev
```

前端将在 `http://localhost:3000` 启动，自动代理 `/api` 和 `/ws` 到后端。

#### 统一模式（推荐生产 / 现场）

构建前端后由后端统一服务：

```bash
cd frontend && npm run build
cd ..
python -m backend.main
# 访问 http://localhost:8000
```

### 15.3 配置系统

编辑 [config/system.json](../config/system.json)，关键配置：

```json
{
  "port": 8000,
  "enable_voice": true,
  "alarm_cooldown": 120,
  "default_suspect_threshold": 90,
  "default_flow_threshold": 0.5,
  "ai_vision_enabled": false
}
```

### 15.4 添加电梯设备

1. 访问系统 → 左侧菜单「电梯管理」
2. 点击「添加电梯」
3. 填写：电梯名称、RTSP 地址（如 `rtsp://192.168.1.100:554/stream1`）、位置描述、摄像机厂商
4. 确认添加

### 15.5 ROI 标定

1. 进入电梯详情页 → 「参数配置」
2. 在视频画面上绘制：
   - 门缝检测区（绿色框）
   - 屏蔽区（灰色框，如广告屏区域）
   - 人员检测区（紫色框，轿厢中心区域）
   - 楼层显示区（黄色框，可选）
3. 点击「保存配置」

### 15.6 检测参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| 困人报警阈值 | 90 秒 | 门关且静止超过此时间触发报警 |
| 提示音时间 | 20 秒 | 在报警前播放轻柔提示音 |
| 挡门超时 | 60 秒 | 门开启超过此时间播放警示 |
| 门方差阈值 | 500 | 门缝区域像素方差阈值 |
| 光流阈值 | 0.5 | 电梯运行时光流幅度阈值 |
| 连续确认帧数 | 5 | 门状态翻转的连续帧数 |

### 15.7 环境变量

| 变量 | 用途 | 默认值 |
|------|------|--------|
| `ELEVATOR_MONITOR_RESOURCE_ROOT` | 资源根目录 | 项目根目录 |
| `ELEVATOR_MONITOR_RUNTIME_ROOT` | 运行时根目录（数据库、日志） | 项目根目录 |
| `ELEVATOR_MONITOR_CONFIG_PATH` | 配置文件路径 | `{RUNTIME_ROOT}/config/system.json` |
| `ELEVATOR_MONITOR_FRONTEND_DIST` | 前端构建产物目录 | `{RESOURCE_ROOT}/frontend/dist` |
| `ELEVATOR_MONITOR_CORS_ORIGINS` | 额外 CORS 源（逗号分隔） | — |
| `HOST` / `PORT` | 覆盖配置中的主机端口 | — |
| `OPENCV_FORCE_DNN_ENGINE` | 强制 OpenCV DNN 引擎 | — |
| `OPENCV_FFMPEG_CAPTURE_OPTIONS` | FFmpeg 捕获选项 | — |

---

## 16. 部署与发布

### 16.1 Windows 部署脚本

[deploy/windows/](../deploy/windows/) 目录提供面向现场交付的最小部署脚本：

| 脚本 | 用途 |
|------|------|
| `check_env.bat` | 检查 Python、Node.js、关键依赖和目录结构 |
| `build_frontend.bat` | 安装前端依赖并构建 `frontend/dist` |
| `start_backend.bat` | 检查环境、必要时构建前端，启动统一服务 |
| `run_preflight_check.bat` | 交付前预检，输出 `logs/deployment-preflight.json` |
| `run_pilot_smoke.bat` | 试点冒烟测试 |
| `build_portable_exe.bat` | 构建绿色版 EXE 发布目录和 ZIP 包 |
| `build_installer_exe.bat` | 构建安装包版 EXE |
| `build_release_package.bat` | 一键构建前端、绿色版、安装包、自检和发布校验 |
| `install_service.bat` / `uninstall_service.bat` | Windows 服务安装 / 卸载 |
| `backup_data.bat` / `restore_data.bat` | 数据备份 / 恢复 |

### 16.2 推荐部署顺序

1. `deploy\windows\check_env.bat`
2. `deploy\windows\build_frontend.bat`（首次部署）
3. `deploy\windows\start_backend.bat`
4. `deploy\windows\run_preflight_check.bat`
5. 预检无阻塞项后执行 `deploy\windows\run_pilot_smoke.bat`

### 16.3 打包发布

**绿色版分发包**：
```bat
deploy\windows\build_portable_exe.bat
```

**安装包版**：
```bat
deploy\windows\build_installer_exe.bat
```

**完整发布包**（最方便分发）：
```bat
deploy\windows\build_release_package.bat
```

### 16.4 访问地址

- 系统首页：`http://localhost:8000`
- 健康检查：`http://localhost:8000/health`
- API 文档：`http://localhost:8000/docs`

### 16.5 PyInstaller 打包

[elevator_backend.spec](../elevator_backend.spec) 配置：
- 入口：`backend\main.py`
- 收集：`fastapi` / `uvicorn` / `pydantic` / `starlette`
- 输出：`ElevatorMonitor.exe`（控制台模式）

---

## 17. 测试体系

### 17.1 前端测试

- **框架**：Vitest 4
- **测试位置**：
  - `frontend/src/**/*.test.js`（与源码同目录）
  - `frontend/tests/*.test.js`（集中测试）
- **运行**：`npm run test`（即 `vitest run`）
- **覆盖范围**（259+ 测试）：
  - 组件测试：`DashboardScreen.test.js`
  - Store 测试：`alarm.test.js` / `elevator.test.js` / `authStore.test.js` / `workOrderStore.test.js` 等
  - 工具函数测试：`aiVisionPreflight.test.js` / `alarmEvidence.test.js` / `dashboardVisuals.test.js` 等
  - 路由测试：`router/index.test.js`
  - Composables 测试：`useRoiCanvas.test.js`
  - 集成测试：`viteBuildChunks.test.js` / `viteProxy.test.js`

### 17.2 后端测试

- **框架**：pytest
- **测试位置**：`build/pytest-temp/`（临时目录）
- **运行**：`pytest`

### 17.3 现场验收测试

- [docs/pilot-acceptance-checklist.md](../docs/pilot-acceptance-checklist.md)：试点验收清单
- [docs/pilot-smoke-runner.md](../docs/pilot-smoke-runner.md)：冒烟测试执行器
- [测试记录表.md](../测试记录表.md)：现场测试记录表

---

## 18. 关键约束与工程约定

### 18.1 硬约束（必须遵守）

1. **检测精度不可降低**：实现优化时必须维持检测准确度
2. **数据库 WAL 模式**：仅在 `_init_db` 初始化时设置一次，不每次连接设置
3. **状态机运行时上下文保护**：更新电梯设置时必须保留 `trap_timer` / `last_alarm_time`，避免运行中调参导致正在计时的困人检测归零而漏报（见 [elevator_monitor.py](../backend/core/elevator_monitor.py) 的 `apply_elevator_settings`，**不调用 `reset()`**）
4. **运动检测灰度输入**：`detect_optical_flow` 接受灰度输入直接处理，避免冗余 BGR↔Gray 转换
5. **ROI 掩码应用**：在运动检测中，掩码应在计算后过滤结果，而非用 `bitwise_and` 预先应用（避免 masked 边缘产生虚假光流）

### 18.2 工程约定

1. **RuntimeContext 模式**：后端使用 `RuntimeContext` 和 `FastAPI app.state` 而非全局变量
2. **薄仓储 + 厚服务**：仓储层仅作持久化解耦边界，业务逻辑集中在服务层
3. **异步回调桥接**：检测器在同步线程中触发回调，通过 `schedule_async_callback` 桥接到事件循环
4. **写操作鉴权**：通过 `require_write_access` 依赖统一拦截，查看无需登录
5. **后端连接韧性**：前端 Vite 代理熔断 + Axios 重连状态 + 顶栏横幅三层协同
6. **请求去重与竞态保护**：各 Store 使用 Map / requestId 防止重复请求和旧数据覆盖
7. **路由状态同步**：AlarmList、WorkOrderList、AuditLog、LifecycleManagement 实现路由 query ↔ 筛选器双向同步
8. **按需引入**：Element Plus 组件与样式按需引入，减少打包体积
9. **限频日志**：高频循环中使用 `RateLimitedPrinter` 节流，避免日志噪声

### 18.3 已知限制

1. **微信推送**：[wechat_push_service.py](../backend/services/wechat_push_service.py) 当前为占位实现，始终返回失败，待接入真实微信 API
2. **大华 / 萤石对讲**：[camera_talkback.py](../backend/services/camera_talkback.py) 中 `BlockedCameraTalkbackAdapter` 返回阻断状态，仅海康 ISAPI 完整实现
3. **Rust 监控引擎**：[rust_monitor_engine_adapter.py](../backend/services/rust_monitor_engine_adapter.py) 为自检适配器，不接管摄像机运行时
4. **系统定位**：辅助预警与联调验证系统，**不替代人工应急系统**

### 18.4 相关文档

- [README.md](../README.md)：项目快速开始
- [docs/system-positioning.md](../docs/system-positioning.md)：系统定位说明
- [docs/operator-runbook.md](../docs/operator-runbook.md)：操作员手册
- [docs/rtsp-field-runbook.md](../docs/rtsp-field-runbook.md)：RTSP 现场调试手册
- [docs/windows-service-deployment.md](../docs/windows-service-deployment.md)：Windows 服务部署
- [docs/rollback-plan.md](../docs/rollback-plan.md)：回滚方案
- [docs/maintenance-checklist.md](../docs/maintenance-checklist.md)：维护检查清单
- [docs/as-built-config.md](../docs/as-built-config.md)：竣工配置
- [docs/portable-exe-usage.md](../docs/portable-exe-usage.md)：绿色版使用说明
- [docs/windows-installer-usage.md](../docs/windows-installer-usage.md)：安装包使用说明
- [docs/release-package-usage.md](../docs/release-package-usage.md)：发布包使用说明
- [docs/supervision-yolo-vision-design.md](../docs/supervision-yolo-vision-design.md)：AI 视觉复核设计
- [docs/opencv5-migration.md](../docs/opencv5-migration.md)：OpenCV 5 迁移说明
- [docs/security-baseline.md](../docs/security-baseline.md)：安全基线
- [docs/现场联调调试操作说明书.md](../docs/现场联调调试操作说明书.md)：现场联调操作说明

---

> 本 Wiki 基于代码静态分析生成，如代码后续演进请同步更新。
