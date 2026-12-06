# 楼层显示辅助运行/停止判断设计

## 目标

在现有“门状态 + 光流 + 人员检测”的基础上，引入楼层数码显示区域作为辅助信号，优先解决以下现场问题：

- 人员在轿厢内活动时容易被误判为电梯运行
- 困人计时容易被错误打断
- 停止/运行状态切换不稳定
- 单靠光流阈值时，对不同摄像机和不同照明条件的适应性差

## 设计结论

本次采用“楼层显示区域变化检测”作为第一阶段方案，不直接把 OCR 识别楼层号作为首发能力。第一阶段只做：

- `floor_display ROI`
- `display_visible`
- `display_changed_recently`
- `display_stable_seconds`

这样可以用最低风险补上一条比整帧光流更贴近真实运行状态的辅助信号，同时避免被不同厂家数码管样式、过曝、闪烁和反光拖进重识别工程。

## 方案对比

### 方案 A：继续只靠光流和门状态调阈值

- 优点：改动最少
- 缺点：无法从根上解决“人一动就运行”的误判，仍然依赖不同现场反复调阈值

### 方案 B：新增楼层显示区域变化检测并参与状态融合

- 优点：实现成本适中，现场收益最大，能明显提升停止/运行判断稳定性
- 缺点：要求现场摄像机能拍到楼层显示区域，且需要额外配置一个 ROI

### 方案 C：直接做 OCR 识别楼层数字和上下箭头

- 优点：长期能力最强，可进一步判断方向、连续楼层跳变和长时间停层
- 缺点：首版风险高，容易被数码管风格、亮度、模糊和反光拖垮

推荐采用方案 B。

## 详细设计

### 1. 新增 ROI 类型

新增 `floor_display` 类型 ROI，表示楼层数码显示板所在区域。

链路要求：

- 电梯模型和 API 允许保存 `floor_display` 类型
- 监控启动时把 `floor_display ROI` 注入 `ElevatorMonitor`
- 后端统计结果里暴露该区域检测结果，便于诊断和联调

### 2. 楼层显示信号抽取

在 `ElevatorMonitor` 中增加轻量级显示区域检测，不引入 OCR。

建议抽取以下字段：

- `visible`: 区域内是否有足够亮度和结构特征，避免黑屏/遮挡时误用
- `changed`: 当前帧与上一份显示区域模板相比是否明显变化
- `changed_recently`: 最近若干秒内是否发生过变化
- `stable_seconds`: 显示内容连续稳定了多久

首版实现建议：

- 使用灰度图
- 使用 ROI 归一化后的小尺寸模板
- 用平均绝对差或结构相似度阈值判断“变化”
- 在不可见时不输出强结论，只回退到原有光流链路

### 3. 运行/停止融合规则

楼层显示不直接替代门状态和光流，而是作为辅助裁决条件。

推荐规则：

- `门开` 仍然最高优先级，直接视为非运行
- `门关 + display_changed_recently=True` 时，提高“运行或刚停止”的置信度
- `门关 + display_stable_seconds` 持续较长，同时光流很低时，优先判为停止
- `门关 + 人员活动 + display 未变化` 时，不要仅凭整帧光流轻易判运行

### 4. 对困人/挡门链路的影响

重点是让“运行判断”更稳，从而减少对困人链路的误伤：

- 减少人员活动导致的假运行
- 减少困人计时反复清零
- 提高“门关 + 人在 + 长时间未动层”的可触发性

挡门报警本身仍然主要由门状态与时间驱动，楼层显示只作为环境辅助，不直接触发挡门。

### 5. 诊断与联调输出

在现有 stats/diagnostics 中增加：

- `floor_display.visible`
- `floor_display.changed`
- `floor_display.changed_recently`
- `floor_display.stable_seconds`
- `floor_display.diff_score`

这样现场能快速判断：

- 是 ROI 没画准
- 是显示板根本拍不到
- 还是变化阈值不合适

## 错误处理

- 未配置 `floor_display ROI`：系统退回原有逻辑，不报错
- 楼层显示不可见：只作为“不可用辅助信号”处理，不强制改状态
- 显示区域太小/越界：返回默认无效结果，避免异常打挂监控线程

## 测试策略

先补失败测试，再补实现：

- `floor_display ROI` 能被保存、加载并注入监控器
- 显示区域变化能输出 `changed_recently`
- 显示稳定计时能累计 `stable_seconds`
- 当光流高但楼层显示稳定时，不应轻易判运行
- 当楼层显示连续变化时，应优先支持运行判断

## 影响范围

- 后端：`backend/models/elevator.py`、`backend/api/elevators.py`、`backend/services/elevator_service.py`、`backend/core/elevator_monitor.py`、`backend/core/state_machine.py`
- 测试：`tests/backend/test_delivery_smoke_flow.py`、`tests/backend/test_monitor_runtime_regressions.py`

## 现场约束

该方案成立的前提是摄像机视角能稳定拍到楼层显示板。

如果现场摄像机拍不到或经常被乘客遮挡，则该能力只能作为“有则增强、无则回退”的辅助链路，不能作为唯一判断依据。
