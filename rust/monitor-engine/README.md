# Rust 监控引擎

这是电梯监控系统的第一阶段 Rust 引擎，当前只承接监控通道注册、自检和诊断快照契约，暂不直接打开 RTSP 视频流。

## 当前能力

- 注册电梯视频通道配置。
- 输出通道诊断快照。
- 自动隐藏 RTSP 用户名和密码。
- 提供命令行自检，方便 Python 后端和部署脚本验证 Rust 二进制可用。

## 本机测试

当前项目路径包含中文，Windows 下建议把 Cargo 目标目录切到纯英文路径：

```powershell
$env:CARGO_TARGET_DIR='E:\cargo-targets\elevator-monitor-engine'
cargo +stable-x86_64-pc-windows-gnu test
```

如果改用 MSVC 工具链，需要先安装 Visual Studio C++ Build Tools 和 Windows SDK。

## 自检命令

```powershell
$env:CARGO_TARGET_DIR='E:\cargo-targets\elevator-monitor-engine'
cargo +stable-x86_64-pc-windows-gnu run -- self-check
```

期望输出为 JSON 快照，示例：

```json
{
  "engine_name": "Rust 监控引擎",
  "status": "ready",
  "channel_count": 0,
  "running_count": 0,
  "channels": []
}
```

后端可通过 `ELEVATOR_MONITOR_RUST_ENGINE` 指定该二进制：

```powershell
$env:ELEVATOR_MONITOR_RUST_ENGINE='E:\cargo-targets\elevator-monitor-engine\debug\monitor-engine.exe'
```

## 下一阶段

Python 后端已经能通过适配器调用该自检命令。下一阶段建议把电梯配置转换为 Rust 通道注册请求，再逐步把单路 RTSP 读取、帧抽样和诊断统计迁移到 Rust。告警状态机、工单和前端接口保持不变。
