# 电梯智能监控系统

基于摄像机视频的疑似困人、门异常辅助监控系统，包含人员证据、运行证据、语音提示、报警留证及工单跟进。纯视频判断需要按机位配置和现场复测，不能替代电梯安全装置、人工救援或值守。

最近发布的测试包版本：**2026.12.04-office-test.4**。源码另有项目权限、员工H5与企业微信应用通知的开发改动，尚未打包发布。安装包在本仓库的 [Releases](../../releases) 中下载；编译产物与真实运行数据不进入Git历史。

## 已有功能

- RTSP视频接入、监控大屏、设备管理、ROI绘制、校准、参数建议与回滚。
- 人员持续证据与门状态分析；区分人员活动与轿厢可靠运行证据，辅助疑似困人判断。
- 门口静止障碍、连续未闭合反弹等门异常提示；不直接识别不可见果核的种类。
- 触发时冻结图像、帧号与状态配对，报警截图、录像及证据包导出。
- 困人安抚、门异常及后续提醒；音频缓存、优先级、停止和办公室模拟联调。
- 语音网络提交、设备响应和人工听感独立记录，超时或取消保留阶段诊断；首声时延需实际测量。
- 疑似吸烟候选识别、静默观察和人工复核，满足条件后再评估语音提示。该功能默认关闭，尚无本项目现场准确率结论。
- 报警处理、责任人、工单、生命周期、审计及可配置的微信通知。
- Windows独立运行程序、模型自检、日志收集及受限次策略保护的后端进程恢复。

## 安装测试版

在Releases下载完整测试ZIP，完整解压后先阅读 `00-总包目录与版本.txt`。

- 运行 `ElevatorMonitor-OfficeTest-20261204-office-test4-setup.exe`，或解压 `portable.zip` 二选一。
- 默认安装目录：`%LOCALAPPDATA%\Programs\ElevatorMonitorOfficeTest`。
- 运行数据目录：`%LOCALAPPDATA%\ElevatorMonitorOfficeTest`；与原实梯测试版分开。
- 关闭旧办公室版后升级。默认语音和推送关闭；设备喇叭、协议、网络及消息资源需逐项配置和验证。
- 随包包含人员和疑似吸烟ONNX模型，无需现场安装Python或Node.js。

## 本轮开发：项目权限与员工手机端

后台新增 `/project-access` 项目与员工管理；员工从 `/m` 使用独立账号登录，按授权项目查看报警、证据并完成接单、到场、处理、主管复核。首次创建员工后启用后台权限隔离，员工不能绕过手机端读取其他项目。

从报警推送进入手机详情后可查看该次事件的截图和辅助画面，显示采集时间及配对状态，支持放大与重试。通知先行发送，截图保存完成后在详情自动补齐。

报警可发送给多名项目值班人员，并独立记录“确认收到”。支持任意一人或全部接收人确认，未确认时按P1/P2/P3规则超时再次提醒；接收确认与接单处理分别留痕。

项目主管有独立报警跟进视图，可查看确认未接单、提醒次数用完、发送异常和接单人撤权等情况；已接单任务可填写原因后转派给本项目有效人员，保留处置时间线，新人员需重新确认到场。

企业微信自建应用适配使用独立持久化通知队列，默认关闭；支持紧急消息优先、受控并发、逐次发送耗时和本地配置预检。办公室测试项目可在页面生成带标记的模拟报警，验证手机端权限及处置，模拟不会触发语音或真实推送。发送结果与人工接单分开记录，真实应用、HTTPS入口及手机锁屏送达仍需联调。配置步骤、迁移说明及办公室测试清单见 [项目手机端与企业微信研发测试说明](docs/项目手机端与企业微信接入-研发与测试说明-20261206.md)。这些开发功能不包含在已发布的test4安装包中。

## 源码开发

建议使用Windows x64、Python **3.12** 和Node.js **22.12+**（当前Vite 8工具链）。摄像机语音兼容性以具体设备测试为准。

在项目根目录用PowerShell执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item config/system.example.json config/system.json
```

如果已有本地配置，保留原文件，不要重复覆盖。示例不包含密码或写入令牌，首次启动生成本机令牌。通过界面添加测试设备和校准区域；本地 `config/system.json`、数据库和日志已被Git忽略。

启动后端：

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

另开终端启动前端：

```powershell
cd frontend
npm ci
npm run dev
```

前端通常为 `http://localhost:3000`，API与WebSocket代理到后端8000。首次可先验证 `http://127.0.0.1:8000/health`。模型和纯视频配置见 [纯视频升级说明](docs/pure-video-upgrade.md)；疑似吸烟复核及边界见 [研发说明](docs/smoking-development.md)。示例默认不启用AI，按所选启动配置和说明启用，并先完成模型预检。

## 测试与打包

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm test
npm run build
```

完整测试可能涉及可选依赖。`test_repository_config_template_does_not_embed_test_runtime_state` 检查已入库的 `config/system.example.json`；测试不应读取或清除现场 `system.json` 中的密码和令牌。

test4发布前已验证：相关后端423项、前端283项及守护脚本4项；实际安装、升级保留设置、WebSocket、冻结模型/TTS和本地模拟语音诊断、120秒服务检查及进程恢复。真实摄像机出声、识别效果、多路容量与长期稳定性仍需现场验证。

办公室版构建入口：先执行前端构建，再运行 `scripts/build_office_test.ps1`；构建机需PyInstaller。最终完整交付包还需安装/升级验证报告及推广材料；已发布包以Releases中的原始ZIP和SHA256为准。

## 测试文档和推广素材

- [全功能操作手册](docs/testing/office-test4/全功能测试操作手册.txt)：59个用例、117条待执行记录。
- [全功能记录表](docs/testing/office-test4/全功能测试记录.csv)。
- [语音状态与诊断专项](docs/testing/office-test4/语音状态与诊断专项说明.txt)。
- [功能介绍和PPT素材说明](docs/promotion/office-test4/功能介绍与PPT素材使用说明.md)：9张实际界面截图、36秒无声截图导览视频。

推广材料的数据均为隔离演示，保留标识，不作为实梯验收或真实播音证据。`docs` 中旧日期的研发/现场记录保留当时版本背景，本轮操作以test4测试文档为准。

## 仓库内容

`backend/` 为FastAPI和视频分析服务，`frontend/` 为Vue界面；`scripts/`、`deploy/`、`packaging/` 为启动和构建工具；`tests/` 与 `backend/tests/` 为测试；`assets/models/` 为模型及来源许可；`data/validation/` 仅包含公开/合成验证素材；`rust/` 为可选实验模块。

真实摄像机凭据、令牌、数据库、反馈原片、虚拟环境、依赖缓存和安装包不提交。第三方模型及公开素材的来源和许可见 `assets/models/`，不改变上游许可，也不据此为本项目声明新的开源授权。
