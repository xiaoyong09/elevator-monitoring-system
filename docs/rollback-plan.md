# 回滚方案

适用范围：当前单机交付形态、手动启动模式、Windows 服务模式、绿色版 EXE、安装包版 EXE。

## 1. 目标

本方案用于在升级、配置变更或联调后出现回归时，将系统恢复到最近一个已验证稳定版本。

当前方案分为四类回滚：

1. 配置回滚
2. 数据回滚
3. 程序包回滚
4. 服务化回滚

## 2. 回滚触发条件

满足任一条件即可进入回滚流程：

- 后端无法启动或健康检查持续失败
- 前端页面白屏、核心页面 404、静态资源明显错配
- 监控启动、报警处理、配置保存等主流程回归
- 现场联调后出现无法快速定位的稳定性问题
- 共享令牌、日志路径、数据库路径等基础配置被错误覆盖

## 3. 回滚前原则

- 先停止当前运行实例，避免继续写入错误数据。
- 先备份当前 `config`、`data`、`logs`，再执行任何覆盖动作。
- 保留“当前版本”和“上一稳定版本”两套目录或压缩包，不要原地覆盖后再去找旧包。
- 回滚完成后必须重新跑 `run_preflight_check.bat`，必要时再跑一次 `run_pilot_smoke.bat --cleanup`。

## 4. 回滚前备份

在项目根目录执行：

```bat
deploy\windows\backup_data.bat
```

默认备份内容：

- `data`
- `config`
- `logs`

生成目录示例：

```text
backups\backup-20260426-221500
```

## 5. 配置回滚

适用场景：

- `config\system.json` 被错误修改
- 端口、数据库路径、共享令牌、WeChat 配置被误改
- 阈值或运行参数改动后系统异常

步骤：

1. 停止当前服务或手动进程。
2. 找到最近一份稳定备份。
3. 从备份中恢复 `config\`，或直接执行：

```bat
deploy\windows\restore_data.bat backups\backup-YYYYMMDD-HHMMSS
```

4. 重新启动系统。
5. 执行 `deploy\windows\run_preflight_check.bat`。

## 6. 数据回滚

适用场景：

- 数据库损坏
- 误删电梯、报警、工单等运行数据
- 当前数据状态已经不可信

步骤：

1. 停止服务。
2. 选择已知稳定的备份目录。
3. 执行：

```bat
deploy\windows\restore_data.bat backups\backup-YYYYMMDD-HHMMSS
```

4. 重新启动服务。
5. 验证电梯列表、报警列表、页面可用性。

注意：

- `restore_data.bat` 会先尝试停止默认服务名 `ElevatorMonitorSystem`。
- 如果现场使用了自定义服务名，需在命令里传第二个参数。

## 7. 程序包回滚

### 7.1 源码目录部署回滚

适用场景：

- 最近一次代码更新、前端重构或依赖变更后出现回归

步骤：

1. 停止当前运行实例。
2. 备份当前 `config`、`data`、`logs`。
3. 用“上一稳定版本”的项目目录替换当前目录，或切回上一稳定包。
4. 恢复备份中的 `config`、`data`。
5. 如旧包未带现成前端产物，执行：

```bat
deploy\windows\build_frontend.bat
```

6. 启动后端并做预检。

### 7.2 绿色版 EXE 回滚

适用场景：

- 新的 `ElevatorMonitor-win-x64-portable.zip` 上线后异常

步骤：

1. 关闭当前 `ElevatorMonitor.exe`。
2. 备份当前运行目录下的 `config`、`data`、`logs`。
3. 解压上一稳定版绿色包到新目录。
4. 将备份的 `config`、`data` 恢复到该目录。
5. 启动旧版 `ElevatorMonitor.exe`。

### 7.3 安装包版回滚

适用场景：

- 新的安装器发布后现场版本不可用

步骤：

1. 停止当前程序。
2. 备份 `%LOCALAPPDATA%\Programs\ElevatorMonitor` 下的 `config`、`data`、`logs`。
3. 使用上一稳定版安装器重新安装，或直接回退到上一稳定绿色包。
4. 恢复备份中的业务数据。

说明：

- 当前安装器是轻量安装器，不是 MSI。
- 当前没有独立“历史版本切换器”，版本回滚依赖保留上一稳定版安装器或绿色包。

## 8. 服务化回滚

适用场景：

- NSSM 服务安装后无法启动
- 服务配置被误改
- 升级后需要切回上一稳定服务入口

步骤：

1. 停止并卸载当前服务：

```bat
deploy\windows\uninstall_service.bat
```

2. 切回上一稳定版本目录。
3. 重新安装服务：

```bat
deploy\windows\install_service.bat
```

4. 校验 `logs\service-stdout.log` 和 `logs\service-stderr.log`。

## 9. 回滚后验收

至少执行以下验证：

- `http://localhost:8000/health` 返回 `200`
- `deploy\windows\run_preflight_check.bat` 无阻塞项
- 首页、电梯列表、报警记录、系统设置页面可打开
- 至少完成一次 `deploy\windows\run_pilot_smoke.bat --cleanup`

如本次回滚涉及真实 RTSP 现场链路，再补做一次：

- 监控启动
- 抓拍成功
- 诊断卡片可刷新

## 10. 当前边界

当前仓库已经具备“可执行回滚 SOP”，但尚未内置完整版本管理系统。

本轮未覆盖：

- 自动化一键版本切换
- 多节点协同回滚
- 数据库跨版本结构迁移回退
- 现场算法参数的自动回放或自动还原

因此，现场交付时必须保留：

- 上一稳定版程序包
- 最近一次完整备份
- 本文档对应的演练记录
