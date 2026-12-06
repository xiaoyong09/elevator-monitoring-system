# 真实 RTSP 现场联调运行手册

本文档用于把当前项目从“软件侧可试点”推进到“现场可联调、可留档”的状态。

> 定位提醒：
> 现场联调期间，本系统仅作为“辅助预警与留档工具”使用，
> **不替代人工应急系统**，也不应作为唯一困人判定依据。

适用范围：

- Windows 10 / 11 单机部署
- 至少 1 路真实 RTSP 摄像头
- 现场人员可配合完成摄像头连通、ROI 标定和联调记录

相关文档：

- [快速启动指南.md](/C:/Users/Administrator/Desktop/电梯监控系统/快速启动指南.md)
- [部署测试指南.md](/C:/Users/Administrator/Desktop/电梯监控系统/部署测试指南.md)
- [试点验收检查清单](/C:/Users/Administrator/Desktop/电梯监控系统/docs/pilot-acceptance-checklist.md)
- [测试记录表.md](/C:/Users/Administrator/Desktop/电梯监控系统/测试记录表.md)
- [pilot-smoke-runner.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/pilot-smoke-runner.md)

## 1. 进场前准备

进场前请先收集以下信息：

- 项目名称 / 现场名称
- 电梯编号 / 楼栋 / 楼层
- 摄像头品牌与型号
- 摄像头 IP、端口、通道号
- RTSP 地址和鉴权方式
- 现场网络访问方式
- 是否具备音频播放条件

建议在现场开始前先确认：

- Windows 主机可访问摄像头 IP
- RTSP 地址已在 VLC 或厂家工具中验证过可播放
- 现场允许保存日志、截图和 smoke 报告

## 2. 推荐联调顺序

在项目根目录依次执行：

```bat
deploy\windows\check_env.bat
deploy\windows\build_frontend.bat
deploy\windows\start_backend.bat
deploy\windows\run_preflight_check.bat
```

确认以下地址正常：

- `http://localhost:8000`
- `http://localhost:8000/health`
- `http://localhost:8000/docs`

并额外确认：

- `logs/deployment-preflight.json` 已生成
- 预检结果没有 `FAIL` 阻塞项
- Windows 自动息屏/睡眠已关闭，避免大屏联调过程中被系统电源策略中断

然后按下面顺序联调：

1. 先跑一次不依赖真实 RTSP 的软件侧 smoke：

```bat
deploy\windows\run_pilot_smoke.bat --cleanup
```

2. 再跑一次真实 RTSP 联调 smoke：

```bat
deploy\windows\run_pilot_smoke.bat ^
  --rtsp-url rtsp://admin:password@192.168.1.101:554/Streaming/Channels/101 ^
  --start-monitor ^
  --require-snapshot ^
  --report-json logs\pilot-live-report.json ^
  --cleanup
```

如需同时采集“抓拍、诊断、校准、重启后的再次抓拍”等证据，建议使用：

```bat
python scripts\pilot_smoke.py ^
  --rtsp-url rtsp://admin:password@192.168.1.101:554/Streaming/Channels/101 ^
  --start-monitor ^
  --require-snapshot ^
  --run-calibrate ^
  --restart-monitor ^
  --evidence-dir logs\pilot-evidence ^
  --report-json logs\pilot-live-report.json ^
  --cleanup
```

如果现场已启用写操作保护，还需要追加：

```bat
  --operator-token your-shared-token
```

3. 最后做页面侧人工验证：
- 电梯详情页实时画面是否正常
- 电梯详情页“现场诊断”卡片点击“刷新诊断”后是否返回当前链路状态
- 电梯详情页“下载抓拍”是否能生成 JPG 附件
- 电梯详情页“复制留档模板”是否能生成可直接粘贴的现场记录文本
- 参数配置页 ROI 是否可绘制和保存
- 自动校准是否可执行
- 报警记录页是否能看到联调过程中产生的数据
- 若验证语音播报，需单独记录是“本机扬声器正常”还是“摄像头外放正常”，两者不能混写

## 3. 现场标准动作

### 3.1 电梯创建

在“电梯管理”页面新增一部现场电梯，至少填写：

- 电梯名称
- RTSP 地址
- 位置描述
- 楼栋 / 楼层
- 摄像机 IP

创建后确认：

- 列表页可见新增记录
- 详情页可打开
- 参数配置页可打开

### 3.2 启动监控

启动监控后重点确认：

- `POST /api/elevators/{id}/start` 返回成功
- 页面不白屏
- 详情页可看到抓拍画面
- 详情页“现场诊断”卡片可以显示摘要、last_error 和建议动作
- `/api/elevators/{id}/snapshot` 返回 `image/jpeg`

### 3.3 ROI 标定

现场至少完成三类 ROI：

- 门缝检测区
- 屏蔽区
- 人员检测区

保存后要刷新页面验证：

- ROI 仍然存在
- 参数没有丢失
- 重新启动监控后仍可使用

### 3.4 自动校准

执行自动校准时，需要记录：

- 执行时间
- 当前视频状态是否稳定
- 校准是否成功返回
- 校准后参数是否保存成功

如果校准失败，优先记录失败信息，不要直接手工覆盖所有参数。

## 4. 常用联调命令

### 4.1 软件侧 smoke

```bat
deploy\windows\run_preflight_check.bat
deploy\windows\run_pilot_smoke.bat --cleanup
```

### 4.2 真实摄像头 smoke

```bat
deploy\windows\run_preflight_check.bat
deploy\windows\run_pilot_smoke.bat ^
  --rtsp-url rtsp://admin:password@192.168.1.101:554/Streaming/Channels/101 ^
  --start-monitor ^
  --require-snapshot ^
  --report-json logs\pilot-live-report.json ^
  --cleanup
```

### 4.3 失败后的诊断接口

如果启动监控失败，优先查看：

- `GET /api/elevators/{id}/diagnostics`
- `GET /api/elevators/{id}/snapshot`

重点关注这些字段：

- `monitor_present`
- `is_running`
- `latest_frame_available`
- `last_error`
- `read_failures`
- `fps`

## 5. 常见失败场景与处理建议

### RTSP 无法连接

优先检查：

- RTSP 地址是否正确
- 用户名密码是否正确
- 摄像头是否允许当前主机访问
- 现场网络、防火墙、交换机 ACL

建议留档：

- 摄像头 IP
- 失败时间
- `diagnostics.last_error`

### 能启动但没有画面

优先检查：

- `latest_frame_available` 是否为 `false`
- `read_failures` 是否持续增加
- 摄像头主码流 / 子码流是否过大
- 码流编码格式是否兼容当前 OpenCV 环境

### 抓拍有画面但页面异常

优先检查：

- `/snapshot` 是否能直接返回图片
- 浏览器控制台是否有 404 或图片加载错误
- 当前电梯详情页是否使用正确 ID

## 6. 现场必须留存的证据

每次真实 RTSP 联调至少保留：

- `logs\pilot-live-report.json`
- 测试记录表
- 试点验收检查清单
- 关键页面截图
- 至少 1 份由详情页导出的抓拍 JPG
- 如有失败，至少一份 diagnostics 输出
- 如使用详情页“复制摘要”或“导出 JSON”，请将结果一并归档
- 如使用详情页“复制留档模板”，建议直接粘贴到测试记录或现场问题单中

建议附带记录：

- 摄像头型号
- RTSP 地址脱敏版本
- 现场网络说明
- ROI 完成截图
- 是否执行自动校准
- 语音播报是否验证

## 7. 联调完成判定

满足以下条件时，可判定本次现场 RTSP 联调完成：

- 后端可启动，健康检查正常
- 至少 1 路真实 RTSP 可稳定接入
- 监控启动成功
- 抓拍接口返回实时画面
- ROI 保存与刷新正常
- 自动校准至少执行 1 次并有记录
- smoke 报告已保存
- 测试记录和验收清单已填写

如果任一阻塞项失败，建议先判定为“继续联调”，不要直接判定为“正式交付可签收”。
