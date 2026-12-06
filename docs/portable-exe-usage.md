# 绿色版 EXE 使用说明

## 1. 适用范围

本说明适用于 Windows 10 / 11 x64 的绿色版发布包：

- 不要求目标电脑安装 Python
- 不要求目标电脑安装 Node.js
- 解压后通过 `ElevatorMonitor.exe` 启动

## 2. 构建绿色版

在打包机上执行：

```bat
deploy\windows\build_portable_exe.bat
```

成功后将得到：

- `dist\ElevatorMonitor\`
- `dist\ElevatorMonitor-win-x64-portable.zip`

## 3. 分发方式

建议分发 `dist\ElevatorMonitor-win-x64-portable.zip`。

用户解压后可直接双击：

```text
ElevatorMonitor\ElevatorMonitor.exe
```

## 4. 首次启动行为

启动后程序会：

1. 选择可写运行目录
2. 初始化 `config`、`data`、`logs`
3. 启动本地服务
4. 自动打开默认浏览器

如果浏览器未自动打开，请手动访问控制台输出的本地地址。

## 5. 数据目录规则

默认优先使用 EXE 所在目录保存：

- `config`
- `data`
- `logs`

如果程序目录不可写，则自动回退到：

```text
%LOCALAPPDATA%\ElevatorMonitor
```

## 6. 当前边界

- 当前版本仍通过浏览器访问，不是完全原生桌面界面
- 语音能力可能受目标电脑系统组件影响
- 绿色版不改变系统定位，仍属于“辅助预警与联调验证系统”
- **不替代人工应急系统**

## 7. 现场建议

- 首次部署后先访问 `/health`
- 再验证首页、电梯列表和配置保存
- 如需真实摄像头联调，配合 [rtsp-field-runbook.md](/C:/Users/Administrator/Desktop/电梯监控系统/docs/rtsp-field-runbook.md) 执行
