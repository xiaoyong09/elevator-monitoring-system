# 交付配置基线说明

本文档记录当前仓库交付包的默认配置基线，以及现场安装后需要补填的“竣工配置”信息。

## 1. 当前交付基线

当前默认配置文件：`config\system.json`

默认运行目录：

- 配置：`config\`
- 数据：`data\`
- 日志：`logs\`
- 备份：`backups\`

默认访问地址：

- 首页：`http://localhost:8000`
- 健康检查：`http://localhost:8000/health`
- API 文档：`http://localhost:8000/docs`

## 2. 默认参数基线

下表为当前仓库默认值，属于“未绑定现场参数”的交付基线：

| 项目 | 默认值 | 说明 |
| --- | --- | --- |
| `host` | `0.0.0.0` | 监听所有网卡 |
| `port` | `8000` | Web 服务端口 |
| `db_path` | `./data/elevator.db` | SQLite 数据库相对路径 |
| `stream_buffer_size` | `1` | 视频缓存深度 |
| `stream_timeout` | `30` | 流读取超时秒数 |
| `enable_voice` | `true` | 语音能力总开关保留开启 |
| `tts_enabled` | `false` | 默认不启用本机 TTS 播报 |
| `tts_engine` | `pyttsx3` | Windows 默认本地 TTS 引擎 |
| `voice_volume` | `0.8` | 本机播报音量 |
| `enable_push` | `false` | 通用推送默认关闭 |
| `push_enabled` | `false` | 保持关闭 |
| `wechat_enabled` | `false` | WeChat 推送默认关闭 |
| `wechat_app_id` | 空 | 现场填写 |
| `wechat_app_secret` | 空 | 现场填写 |
| `wechat_template_id_trap` | 空 | 现场填写 |
| `wechat_template_id_door_block` | 空 | 现场填写 |
| `wechat_validation_status` | `never` | 默认未验证 |
| `log_level` | `INFO` | 默认日志级别 |
| `log_path` | `./logs` | 日志目录 |
| `auth_enabled` | `true` | 现场交付包默认启用共享令牌写保护；源码开发可通过 `ELEVATOR_MONITOR_ALLOW_OPEN_WRITE=1` 显式关闭 |
| `operator_token` | 运行态自动生成非空值 | 不应写入源码库；可通过 `ELEVATOR_MONITOR_OPERATOR_TOKEN` 指定现场令牌 |
| `default_suspect_threshold` | `90` | 困人默认阈值 |
| `default_tip_time` | `20` | 提示时间 |
| `default_door_block_time` | `60` | 挡门时间 |
| `default_door_stable_time` | `3` | 门稳定时间 |
| `default_door_variance` | `500.0` | 门区变化阈值 |
| `default_flow_threshold` | `0.5` | 运动流量阈值 |
| `default_consecutive_frames` | `5` | 连续帧阈值 |

## 3. 交付包目录基线

现场交付时建议至少包含以下内容：

- `backend\`
- `frontend\dist\`
- `config\system.json`
- `deploy\windows\`
- `docs\`
- `scripts\`

如果使用分发包：

- 绿色版：`dist\ElevatorMonitor-win-x64-portable.zip`
- 安装包版：`dist\ElevatorMonitor-win-x64-setup.exe`

## 4. 服务化基线

当前服务化方式：

- 方案：NSSM 包装 `python -m uvicorn backend.main:app`
- 默认服务名：`ElevatorMonitorSystem`
- 标准输出日志：`logs\service-stdout.log`
- 标准错误日志：`logs\service-stderr.log`
- 单文件轮转阈值：`10 MB`

## 5. 预检与联调基线

当前交付默认包含：

- `deploy\windows\run_preflight_check.bat`
- `scripts\deployment_preflight.py`
- `deploy\windows\run_pilot_smoke.bat`
- `scripts\pilot_smoke.py`

预检输出：

- `logs\deployment-preflight.json`

联调留档常用输出：

- `logs\pilot-live-report.json`
- `logs\pilot-evidence\`

## 6. 现场竣工信息待补

下表为现场安装完成后需要补填的信息：

| 项目 | 待填写 |
| --- | --- |
| 现场名称 / 项目名称 | |
| 安装日期 | |
| 设备主机名称 | |
| Windows 版本 | |
| 部署形态（源码 / 服务 / 绿色版 / 安装包） | |
| 实际运行根目录 | |
| 实际服务名 | |
| 实际访问地址 | |
| 实际数据库文件路径 | |
| 实际日志目录 | |
| 是否启用共享令牌写保护 | |
| 共享令牌保管方式 | |
| 是否启用本机 TTS | |
| 是否交付摄像头外放能力 | |
| 是否启用 WeChat 推送 | |
| 现场摄像头品牌 / 型号 / 数量 | |
| 已接入电梯数量 | |
| 备份目录与备份频率 | |
| 上一稳定版程序包存放位置 | |

## 7. 现场偏差记录

如现场配置偏离默认基线，必须单独记录，至少包括：

- 端口改动
- 数据库路径改动
- 日志路径改动
- 共享令牌启用状态
- 语音或消息推送启用状态
- 任何现场特定阈值或 ROI 约束

## 8. 变更控制要求

- 共享令牌、WeChat 密钥、现场账号信息不得提交回源码仓库默认配置。
- 任何现场参数变更前，先执行 `deploy\windows\backup_data.bat`。
- 参数变更后，至少重跑一次 `deploy\windows\run_preflight_check.bat`。
