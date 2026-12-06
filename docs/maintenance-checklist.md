# 运维维护检查清单

适用范围：当前单机交付、试点运行、有限范围现场联调。

## 1. 每日或每班次检查

- [ ] 主机正常开机，无自动睡眠或息屏干扰
- [ ] `http://localhost:8000/health` 返回 `200`
- [ ] 首页、电梯列表、报警记录、设置页可打开
- [ ] `deploy\windows\run_preflight_check.bat` 已执行
- [ ] `logs\deployment-preflight.json` 已生成并归档
- [ ] `logs`、`data` 所在磁盘空间充足
- [ ] 昨日或上一班次未关闭的报警已复核
- [ ] 如启用共享令牌，值守人员掌握当前令牌

## 2. 每周检查

- [ ] 执行一次 `deploy\windows\backup_data.bat`
- [ ] 检查 `logs\service-stderr.log` 是否存在持续异常
- [ ] 抽查至少 1 台电梯的抓拍是否正常
- [ ] 抽查至少 1 台电梯的“现场诊断”信息是否可刷新
- [ ] 检查 `config\system.json` 是否仍符合现场约定
- [ ] 检查 `backups\` 中最近备份是否完整

## 3. 每月检查

- [ ] 复核 Windows 更新、杀毒、组策略是否影响摄像头访问或本地端口
- [ ] 复核磁盘空间、日志增长速度和备份保留策略
- [ ] 复核服务是否可正常停止、启动、重启
- [ ] 至少执行一次 `deploy\windows\run_pilot_smoke.bat --cleanup`
- [ ] 对照 `docs\as-built-config.md` 更新现场竣工配置
- [ ] 复核上一稳定版程序包是否仍可获取

## 4. 每次变更前

- [ ] 记录变更时间、执行人、变更内容
- [ ] 先执行 `deploy\windows\backup_data.bat`
- [ ] 确认是否需要停服务
- [ ] 确认是否涉及端口、数据库路径、共享令牌、WeChat 密钥等敏感配置
- [ ] 如变更 RTSP、ROI 或阈值，先确认现场是否允许短暂停机

## 5. 每次变更后

- [ ] 重新启动服务或应用
- [ ] 重新跑 `deploy\windows\run_preflight_check.bat`
- [ ] 页面访问正常
- [ ] 至少验证 1 台电梯的监控启动与抓拍
- [ ] 如改动配置，确认刷新后仍能读到新值
- [ ] 如改动服务化脚本，确认服务可重启
- [ ] 如改动分发包，保留旧包并更新回滚记录

## 6. 常见维护动作

### 6.1 日志检查

- 看 `logs\service-stderr.log` 是否有连续报错
- 看 `logs\service-stdout.log` 是否有重复重启或初始化失败
- 如出现异常，记录时间点和对应电梯

### 6.2 数据备份

推荐在以下场景执行：

- 配置变更前
- 升级前
- 现场联调前
- 问题复现前

执行命令：

```bat
deploy\windows\backup_data.bat
```

### 6.3 数据恢复

执行命令：

```bat
deploy\windows\restore_data.bat backups\backup-YYYYMMDD-HHMMSS
```

恢复后必须：

- 重新启动系统
- 重跑预检
- 抽查主页面和 1 次 smoke

## 7. 需要人工升级处理的维护事件

- 连续 RTSP 拉流失败
- SQLite 数据库损坏或权限异常
- 前端构建产物丢失
- 服务安装失败或服务无法拉起
- 共享令牌需要更换
- 误报 / 漏报明显上升，需要重新评估算法参数
