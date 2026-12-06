# 一键发布打包说明

## 1. 推荐入口

在项目根目录双击或执行：

```bat
一键打包发布.bat
```

等价命令：

```bat
deploy\windows\build_release_package.bat
```

该入口会依次完成：

1. 运行前端测试。
2. 构建前端静态资源。
3. 构建绿色版目录和 ZIP。
4. 构建安装包版 EXE。
5. 启动绿色版做一次 `/health` 自检。
6. 生成发布校验说明和 SHA256 哈希。
7. 汇总安装包和绿色版到本次发布目录。

## 2. 输出文件

成功后重点看这些文件：

```text
dist\ElevatorMonitor-win-x64-setup.exe
dist\ElevatorMonitor-win-x64-portable.zip
dist\release-latest.txt
dist\release-latest.json
dist\ElevatorMonitor-release-<时间戳>\
```

正式发给现场电脑，优先使用：

```text
dist\ElevatorMonitor-win-x64-setup.exe
```

临时试跑或不方便安装时，使用：

```text
dist\ElevatorMonitor-win-x64-portable.zip
```

## 3. 目标电脑要求

- Windows 10 / 11 x64。
- 不要求安装 Python。
- 不要求安装 Node.js。
- 首次启动时允许本地服务监听 `127.0.0.1:8000`。

## 4. 打包机要求

打包机需要：

- Node.js / npm。
- Python。
- 项目 Python 依赖。
- PyInstaller。

脚本会优先使用项目内：

```text
.venv\Scripts\python.exe
```

如果当前 Python 环境缺少 PyInstaller，可以执行：

```bat
deploy\windows\build_release_package.bat -InstallMissingBuildTools
```

该参数会把 `requirements.txt`、`pyinstaller` 和 `pytest` 安装到脚本选中的 Python 环境。

## 5. 常用参数

跳过前端测试：

```bat
deploy\windows\build_release_package.bat -SkipTests
```

跳过绿色版启动自检：

```bat
deploy\windows\build_release_package.bat -SkipPortableSmoke
```

指定发布标识：

```bat
deploy\windows\build_release_package.bat -ReleaseTag YYYYMMDD-HHMMSS
```

只生成产物和校验文件，不额外汇总到发布目录：

```bat
deploy\windows\build_release_package.bat -NoReleaseFolder
```

## 6. 发包前检查

发给别人前至少确认：

1. `dist\release-latest.txt` 里绿色版自检为 `PASS`。如果发固定现场包，则以对应的 `dist\release-<发布标识>.txt` 和发布目录内 `03-check\release-<发布标识>.*` 为准。
2. 安装包和绿色版 ZIP 的 SHA256 已记录。
3. 目标电脑启动后能访问 `http://127.0.0.1:8000/health`。
4. 现场人员知道安装包和绿色版二选一即可，不需要两个都运行。
