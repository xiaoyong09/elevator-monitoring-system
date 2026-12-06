# 现场操作运行手册

适用范围：当前单机交付形态、Windows 10 / 11、本地 FastAPI + 前端静态包 + SQLite。

> 定位提醒：
> 当前版本用于“辅助预警、联调留档、现场排障”，
> **不替代人工应急系统**，也不应作为唯一困人判定依据。

## 1. 交接资料

现场交接时，至少应同时提供以下文件：

- `deploy\windows\README.md`
- `docs\windows-service-deployment.md`
- `docs\operator-runbook.md`
- `docs\rollback-plan.md`
- `docs\as-built-config.md`
- `docs\maintenance-checklist.md`
- `docs\pilot-acceptance-checklist.md`
- `docs\rtsp-field-runbook.md`

## 2. 每班次开机前检查

- 确认电脑未启用自动息屏、自动睡眠。
- 确认摄像头、交换机、现场网络、电源均正常。
- 确认磁盘有足够空间保留 `logs`、`data`、`backups`。
- 如已启用共享令牌，确认值守人员掌握当前 `X-Operator-Token`。
- 如采用 Windows 服务方式运行，确认服务名与交付记录一致，默认服务名为 `ElevatorMonitorSystem`。

## 3. 启动方式

### 3.1 手动启动

在项目根目录执行：

```bat
deploy\windows\check_env.bat
deploy\windows\start_backend.bat
```

启动后访问：

- `http://localhost:8000`
- `http://localhost:8000/health`
- `http://localhost:8000/docs`

### 3.2 Windows 服务启动

如果已安装 NSSM 服务，可执行：

```bat
sc start ElevatorMonitorSystem
```

或在“服务”管理器中启动对应服务。

## 4. 启动后必须执行的核对项

启动成功后立即执行：

```bat
deploy\windows\run_preflight_check.bat
```

要求：

- `logs\deployment-preflight.json` 已生成。
- 预检结果不存在 `FAIL` 阻塞项。
- 若存在 `WARN`，必须在值守记录中写明原因和处理决定。

页面侧最少核对：

- 首页可打开。
- 电梯列表页可打开。
- 报警记录页可打开。
- 系统设置页可打开。

## 5. 日常操作基线

### 5.1 电梯台账

- 新增电梯时必须记录电梯名称、楼栋、楼层、摄像头 IP、RTSP 地址来源。
- 修改 RTSP 地址、ROI、默认阈值前，先做一次配置备份。
- 现场未确认的视频源，不要直接覆盖已稳定运行的电梯配置。

### 5.2 监控启停

- 启动监控后，先看详情页实时抓拍和“现场诊断”卡片。
- 停止监控前，先确认当前没有正在处置的报警。
- 若启动失败，不要连续高频点击“启动监控”；先看诊断信息和日志。

### 5.3 报警处理

推荐顺序：

1. 打开报警详情，确认电梯编号、时间、报警类型。
2. 到对应电梯详情页查看抓拍和诊断摘要。
3. 确认后点击“开始处理”。
4. 处理完成后更新为“已解决”或“已关闭”。
5. 在备注中写明现场处理结果、人工核实情况和异常原因。

## 6. 常见故障处理

### 6.1 页面打不开

先检查：

- `http://localhost:8000/health` 是否返回 `200`
- 手动启动窗口或服务是否仍在运行
- `logs\service-stderr.log` 或控制台是否有异常

### 6.2 监控启动失败

先检查：

- RTSP 地址、账号密码是否正确
- 摄像头网络是否可达
- 电梯详情页“现场诊断”中的 `last_error`
- 预检输出是否有阻塞项

建议留档：

- 故障发生时间
- 电梯名称 / ID
- `diagnostics` 输出
- `service-stderr.log` 相关片段

### 6.3 抓拍没有画面

先检查：

- `/api/elevators/{id}/snapshot` 是否返回图片
- `latest_frame_available` 是否为 `false`
- `read_failures` 是否持续增加
- 摄像头主码流 / 子码流是否过大

### 6.4 自动校准失败

先检查：

- 当前画面是否稳定
- ROI 是否已保存
- 现场光照和门区画面是否明显变化

处理原则：

- 先记录失败信息，不要立刻大范围手工改阈值。
- 如当天摄像头角度、补光、码流参数刚变更，先恢复原始视频条件。

### 6.5 语音测试结果与预期不符

必须区分两类结果：

- 设置页语音测试通过：只代表本机扬声器链路正常。
- 摄像头外放通过：代表厂家对讲或音频注入链路已单独打通。

不能把这两类结果混写成“语音已验证”。

## 7. 日志与留档路径

默认路径：

- 配置：`config\system.json`
- 数据库：`data\elevator.db`
- 常规日志：`logs\`
- 服务日志：`logs\service-stdout.log`、`logs\service-stderr.log`
- 预检报告：`logs\deployment-preflight.json`
- 现场 smoke 报告：`logs\pilot-live-report.json`
- 备份目录：`backups\`

## 8. 关机或停机步骤

### 8.1 手动模式

- 在运行窗口中按 `Ctrl+C`
- 确认端口释放
- 如有未完成留档，先保存日志和截图

### 8.2 服务模式

```bat
sc stop ElevatorMonitorSystem
```

停机前建议：

- 先确认无关键报警正在处理中
- 先做一次 `backup_data.bat`

## 9. 需要升级处置的情况

以下情况不建议现场值守人员自行处理，应升级给项目维护人员：

- 连续出现 RTSP 连接失败且网络侧已排除
- SQLite 文件损坏或磁盘写入失败
- 前端页面白屏、路由异常或明显版本错配
- Windows 服务无法安装、无法启动或重启后丢失
- 共享令牌遗失、泄露或需要更换
- 同一电梯连续出现误报 / 漏报，需要重新评估参数
