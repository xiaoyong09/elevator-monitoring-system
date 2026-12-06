# 电梯智能监控系统

基于摄像机视频的疑似困人、门异常辅助监控系统，包含人员证据、运行证据、语音提示、报警留证及工单跟进。纯视频判断需要按机位配置和现场复测，不能替代电梯安全装置、人工救援或值守。

当前源码与测试包版本：**2026.12.04-office-test.4**。源码上传日期：2026-12-06。安装包在本仓库的 [Releases](../../releases) 中下载；编译产物与真实运行数据不进入Git历史。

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
.\.venv\Scripts\python.exe -m pytest backend/tests tests/backend -q
cd frontend
npm test
npm run build
```

完整测试可能涉及可选依赖。`test_repository_system_json_does_not_embed_test_runtime_state` 检查配置模板的默认状态，应在刚复制默认示例的隔离环境执行，不能为通过检查而清除已有现场配置。

当前发布前已验证：相关后端423项、前端283项及守护脚本4项；实际安装、升级保留设置、WebSocket、冻结模型/TTS和本地模拟语音诊断、120秒服务检查及进程恢复。真实摄像机出声、识别效果、多路容量与长期稳定性仍需现场验证。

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
