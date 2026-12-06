# 智能抽帧调度 设计稿

**目标**  
在 30 路及以上的场景下，通过“运行状态 + 运动强度”动态调整处理帧率，优先保证稳定性与不卡顿。

## 背景与约束
- 当前每路视频持续解码与处理，CPU 与带宽成为瓶颈。
- 需要在不大改架构的情况下落地（最小侵入）。
- 优先稳定性，允许降低实时性。

## 方案概述（方案 A）
在 `ElevatorMonitor._process_loop` 中加入动态抽帧逻辑：  
通过“运行状态 + 运动强度”决定目标 FPS，用时间间隔控制是否进入 `_process_frame`。

### 目标帧率策略（默认）
- 运行/开门/关门：5 fps  
- 静止且低运动：1 fps  
- 静止但高运动：3 fps  

运动强度阈值：使用 `motion_detector` 的 `flow_mag`，默认阈值 `0.35`。

## 关键设计点
### 状态来源
- 使用 `state_machine.get_status()` 获取当前状态。  
（状态映射到 running/open/idle 等枚举或字符串）

### 运动强度来源
- 使用 `motion_detector` 在上一轮统计中的 `flow_mag`。  
- 若无统计值，默认按“静止且低运动”处理。

### 抽帧机制
- 新增 `self._last_process_at` 记录上次处理时间。  
- 每帧读取后，根据目标 fps 计算最小处理间隔：`1 / target_fps`。  
- 若未达到间隔，直接跳过处理。

## 组件改动
- `backend/core/elevator_monitor.py`  
  - 新增 `_last_process_at` 字段  
  - 新增 `_get_target_fps(state, motion_mag)`  
  - 新增 `_should_process(now, target_fps)`  
  - 在 `_process_loop` 中调用

## 异常处理
- 若状态或运动强度未知：使用 1 fps 作为保守值。

## 测试与验收
- 单元测试：给定状态与 motion 强度，返回 fps 是否符合策略。  
- 手动验证：高负载下 FPS 稳定，CPU 占用明显下降。

## 风险
- 抽帧过低可能影响告警实时性，需要现场试点调参。
- 状态/运动强度获取不稳定时可能造成频率抖动。

