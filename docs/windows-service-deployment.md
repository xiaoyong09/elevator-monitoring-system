# Windows 服务化部署说明

## 1. 目标

本说明用于把当前项目从“手动启动”提升到“Windows 主机可通过服务方式启动”的最小交付形态。

当前方案基于 **NSSM**（Non-Sucking Service Manager）包装 Python 进程。

## 2. 前提条件

- Windows 10 / 11
- Python 已安装并在 PATH 中可用
- 已完成前端构建
- 已完成 `deploy\windows\check_env.bat`
- 已安装 NSSM，或通过环境变量 `NSSM_EXE` 指向 `nssm.exe`

## 3. 安装步骤

先确认项目根目录可正常手动启动：

```bat
deploy\windows\build_frontend.bat
deploy\windows\start_backend.bat
```

确认无误后安装服务：

```bat
deploy\windows\install_service.bat
```

如需自定义服务名：

```bat
deploy\windows\install_service.bat ElevatorMonitorSystem-SiteA
```

## 4. 卸载服务

```bat
deploy\windows\uninstall_service.bat
```

## 5. 备份与恢复

创建数据备份：

```bat
deploy\windows\backup_data.bat
```

从某个备份目录恢复：

```bat
deploy\windows\restore_data.bat backups\backup-20260404-120000
```

默认会处理以下目录：

- `data`
- `config`
- `logs`

## 6. 服务日志

服务安装脚本会将标准输出和标准错误写到：

- `logs\service-stdout.log`
- `logs\service-stderr.log`

默认开启日志轮转，单文件大小为 10 MB。

## 7. 当前边界

当前服务化能力仍属于最小实现，适合试点和现场联调，不代表正式运维方案已经完善。

仍建议继续补齐：

- 账号权限和访问控制
- 更完整的日志轮转与归档策略
- 监控与告警
- 服务重启策略演练
- 数据库备份恢复演练记录
- 回滚到上一个稳定版本的正式 SOP

## 8. 定位提醒

即使服务化部署完成，当前系统仍应按“辅助预警系统”使用，
**不替代人工应急系统**。
