# Windows 部署说明

本目录提供面向现场交付的最小部署脚本，适用于单机试点环境。

> 定位提醒：
> 当前版本定位为“电梯辅助预警与联调验证系统”，用于辅助值守和现场联调，
> **不替代人工应急系统**。详细说明见
> [system-positioning.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/system-positioning.md)。

## 文件说明

- `check_env.bat`：检查 Python、Node.js、关键依赖和目录结构。
- `build_frontend.bat`：安装前端依赖并构建 `frontend/dist`。
- `start_backend.bat`：检查环境、必要时构建前端，然后启动统一服务入口。
- `run_preflight_check.bat`：执行交付前预检，输出 `logs/deployment-preflight.json` 并汇总阻塞项/告警项。
- `build_portable_exe.bat`：构建绿色版 EXE 发布目录和 ZIP 包。
- `build_installer_exe.bat`：构建安装包版 EXE。
- `build_release_package.bat`：一键构建前端、绿色版、安装包、启动自检和发布校验说明。

## 交付文档

- [windows-service-deployment.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/windows-service-deployment.md)
- [operator-runbook.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/operator-runbook.md)
- [rollback-plan.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/rollback-plan.md)
- [as-built-config.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/as-built-config.md)
- [maintenance-checklist.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/maintenance-checklist.md)
- [portable-exe-usage.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/portable-exe-usage.md)
- [windows-installer-usage.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/windows-installer-usage.md)
- [release-package-usage.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/release-package-usage.md)

## 推荐使用顺序

1. 在项目根目录运行 `deploy\windows\check_env.bat`
2. 首次部署执行 `deploy\windows\build_frontend.bat`
3. 执行 `deploy\windows\start_backend.bat`
4. 执行 `deploy\windows\run_preflight_check.bat`
5. 预检无阻塞项后，再执行 `deploy\windows\run_pilot_smoke.bat`

如需构建绿色版分发包，执行：

```bat
deploy\windows\build_portable_exe.bat
```

如需构建安装包版，执行：

```bat
deploy\windows\build_installer_exe.bat
```

如需生成最方便分发给其他电脑的完整发布包，优先执行：

```bat
一键打包发布.bat
```

或：

```bat
deploy\windows\build_release_package.bat
```

## 访问地址

- 系统首页：`http://localhost:8000`
- 健康检查：`http://localhost:8000/health`
- API 文档：`http://localhost:8000/docs`

## 当前适用范围

- 适合开发环境、自测环境、现场试点环境。
- 前端通过后端统一对外服务，不需要额外单独启动 Vite。
- 摄像头、RTSP、语音播报等能力仍依赖现场硬件和网络条件。

## 交付前建议

- 先按 [部署测试指南.md](/C:/Users/Administrator/Desktop/电梯监控系统/部署测试指南.md) 完成一次完整部署演练。
- 现场大屏或真实 RTSP 联调前，先关闭 Windows 自动息屏/睡眠，避免监控恢复链路被系统电源策略打断。
- 系统设置里的语音测试默认只验证本机扬声器；若要摄像头外放，必须额外交付对应厂商的语音对讲适配链路。
- 现场验收时同步填写 [测试记录表.md](/C:/Users/Administrator/Desktop/电梯监控系统/测试记录表.md)。
