# Rust 监控引擎第一阶段接入说明

## 目标

本阶段不是一次性重写系统，而是在现有 Python 监控链路旁边新增一个可测试、可自检的 Rust 引擎契约。这样可以先验证运行环境、诊断数据结构和部署方式，再逐步把高 CPU 的视频读取与抽帧逻辑迁移过去。

## 已完成边界

- 新增 `rust/monitor-engine` crate。
- 新增 `MonitorEngine`、`ChannelConfig`、`ChannelDiagnostics`、`EngineSnapshot`。
- 支持注册通道、生成诊断快照、隐藏 RTSP 凭据。
- 支持 `monitor-engine self-check` 输出 JSON 自检快照。
- 新增 Python 适配器 `backend/services/rust_monitor_engine_adapter.py`。
- 电梯诊断接口会返回 `rust_engine` 字段，用于展示 Rust 引擎是否已接入、自检是否通过。
- 已通过 Rust 契约测试，测试命令见 `rust/monitor-engine/README.md`。

## 现有 Python 桥接点

当前系统的实际监控入口仍在：

- `backend/services/monitor_lifecycle_service.py`
- `backend/services/elevator_service.py`
- `backend/core/elevator_monitor.py`

其中 `MonitorLifecycleService` 负责启动、停止和重启监控实例，`ElevatorService` 负责创建 `ElevatorMonitor`，`ElevatorMonitor` 继续负责 OpenCV 连接、抽帧、门状态、人员占用、AI 低频复核和告警回调。

第一阶段建议只在后端启动时增加 Rust 自检，不改变现有监控启动行为。自检通过后，可以在管理后台展示“Rust 引擎可用”；自检失败时，系统继续使用当前 Python 链路。

当前实现已经把自检接入单路电梯诊断：

- 请求：`GET /api/elevators/{elevator_id}/diagnostics`
- 字段：`rust_engine`
- 自检成功：`available=true`，`health_label=就绪`
- 自检失败：`available=false`，并返回中文 `summary` 和 `suggested_actions`

## Rust 二进制路径

后端会按下面顺序寻找 `monitor-engine`：

1. `SystemConfig.rust_monitor_engine_path`，如果运行时配置对象里存在该字段。
2. 环境变量 `ELEVATOR_MONITOR_RUST_ENGINE`。
3. 环境变量 `ELEVATOR_MONITOR_RUST_TARGET_DIR` 或 `CARGO_TARGET_DIR` 下的 `release/debug` 构建产物。
4. 项目内 `rust/monitor-engine/target/release` 或 `target/debug` 构建产物。

在当前 Windows 中文路径环境下，推荐使用外部英文目标目录：

```powershell
$env:CARGO_TARGET_DIR='E:\cargo-targets\elevator-monitor-engine'
cd rust\monitor-engine
cargo +stable-x86_64-pc-windows-gnu build
$env:ELEVATOR_MONITOR_RUST_ENGINE='E:\cargo-targets\elevator-monitor-engine\debug\monitor-engine.exe'
```

## 推荐迁移顺序

1. 在管理后台展示 `rust_engine` 自检状态。
2. 增加 Python 侧通道注册适配器，把电梯配置转换为 `ChannelConfig`。
3. Rust 先实现单路 RTSP 读取和帧可用性诊断，不输出业务告警。
4. Python 继续消费原有告警与工单接口，只读取 Rust 的帧状态、读取失败次数和在线状态。
5. 稳定后再迁移抽帧、运动统计和视频冻结检测。

## 不在本阶段改变的内容

- 不替换 Vue 前端。
- 不替换现有告警、工单、责任人和审计接口。
- 不替换 Python 业务服务。
- 不直接接入视觉识别模型。
- 不改变数据库结构。

## 验收标准

- Rust 测试通过。
- 自检命令可输出中文引擎名和 JSON 快照。
- Python 原有监控链路不受影响。
- 后续桥接失败时可以回退到纯 Python 运行。
