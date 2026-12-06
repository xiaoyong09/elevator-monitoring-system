# 海康主线语音闭环设计

## 范围

本轮研发按已确认主线推进，只聚焦一条最小可交付路径：

- 优先支持海康本地对讲链路
- 支持萤石 `CS-H4-V201-1H3WKFL` 走海康兼容本地链路
- 先稳定挡门语音警示
- 再打通困人 `tip` 安抚
- 多品牌扩展放到后续阶段

本轮不承诺大华或萤石云平台语音外放全面打通，也不做大范围 UI 重构。

## 现状总结

- `door_block` 报警已经会走 `VoiceService.speak_door_block(...)`
- `trap` 报警已经会走 `VoiceService.speak_trap_alarm(...)`
- 海康本地对讲适配器已经存在，萤石指定型号可复用海康兼容链路
- 状态机已经具备 `tip_notification_time` 和 `on_notification` 事件
- 但 `ElevatorService` 没有把 `on_notification` 向上抛出，`backend/main.py` 也没有消费该事件，所以“先安抚再报警”没有真正落地

## 方案对比

### 方案 A：继续只做困人最终报警语音

- 优点：改动最小
- 缺点：与“先安抚后报警”的产品目标不一致，现场体感差

### 方案 B：一次性补齐 tip、报警留痕、失败回退、多品牌

- 优点：目标完整
- 缺点：改动面过大，联调风险高，不适合当前主线推进

### 方案 C：先打通海康主线 tip 闭环，再补语音留痕和回退

- 优点：最符合当前阶段目标，改动集中，容易现场复测
- 缺点：多品牌和更强韧性的能力需要后续迭代

推荐采用方案 C。

## 选定设计

### 1. 新增通知事件上抛链路

`ElevatorMonitor` 已经会发出 `on_notification`，本轮在 `ElevatorService` 中新增同名回调通道：

- 在 `_callbacks` 增加 `on_notification`
- 启动监控时把 `monitor.register_callback("on_notification", self._handle_notification)` 接上
- 在 `_handle_notification(...)` 中把 `elevator_id` 与 `notification_type` 向上透传

这样主进程就能收到 `tip` 类通知，而不需要直接依赖监控器内部实现。

### 2. 主进程消费 `tip` 通知并调用语音服务

在 `backend/main.py` 中新增通知回调：

- 监听 `elevator_service.register_callback("on_notification", ...)`
- 当 `notification_type == "tip"` 时，取目标电梯并调用 `voice_service.speak_tip(elevator=...)`
- 与现有报警语音一样，复用运行时上下文，不引入新的全局单例

这样海康/萤石本地海康兼容电梯在 `tip` 阶段就能尝试摄像机外放安抚。

### 3. 保持现有挡门与困人报警语音链路不变

本轮不重写 `door_block` / `trap` 报警语音分发逻辑，只做两点保证：

- 现有挡门链路继续保持可用
- 新增测试覆盖 `speak_tip(...)` 的摄像机分发行为，确保 `trap_tip` 预设能走同一路径

### 4. 暂不引入新的回退策略

上一次讨论中“摄像机失败是否自动回退本机扬声器”还没有单独定版，本轮先不改变既有回退语义：

- 对摄像机链路，继续保持“能外放就外放，失败则返回结构化失败”
- 回退策略单独作为后续任务，不与 `tip` 打通混在一起

这样可以避免在现场主链路尚未收敛时同时引入新的运维语义。

## 测试策略

### 后端

- `VoiceService` 测试新增 `speak_tip(elevator=...)`，验证海康链路会走摄像机适配器并使用 `trap_tip` 预设
- `app` 生命周期测试新增通知分发覆盖，验证主进程收到 `tip` 后会调用 `voice_service.speak_tip(...)`

### 回归

- 既有 `door_block` / `trap` 语音测试应保持通过
- 既有运行时上下文和生命周期测试应保持通过

## 验收口径

本轮完成后，现场可以明确验证：

- 海康本地电梯：挡门报警语音仍可触发
- 海康本地电梯：困人达到 `tip_notification_time` 时可先播安抚语音
- 萤石 `CS-H4-V201-1H3WKFL` 在海康兼容局域网 RTSP 条件下可复用同一路径
- 大华及其他未打通品牌继续返回真实能力边界，不伪装为已支持
