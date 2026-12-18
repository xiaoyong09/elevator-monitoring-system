# -*- mode: python ; coding: utf-8 -*-
import importlib.util
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules


project_root = Path(SPECPATH).resolve().parent

backend_hiddenimports = collect_submodules("backend")
uvicorn_hiddenimports = collect_submodules("uvicorn")
websockets_hiddenimports = collect_submodules("websockets")

datas = [
    (str(project_root / "frontend" / "dist"), "frontend/dist"),
    (str(project_root / "packaging" / "system.json"), "config"),
    (str(project_root / "assets" / "models"), "assets/models"),
    (str(project_root / "docs" / "system-positioning.md"), "docs"),
    (str(project_root / "docs" / "portable-exe-usage.md"), "docs"),
    (str(project_root / "docs" / "pilot-acceptance-checklist.md"), "docs"),
    (str(project_root / "docs" / "rtsp-field-runbook.md"), "docs"),
    (str(project_root / "docs" / "现场联调调试操作说明书.md"), "docs"),
    (str(project_root / "docs" / "现场联调调试操作说明书_v2.pdf"), "docs"),
    (str(project_root / "docs" / "电梯监控系统-试点现场联调操作说明及测试验收表.docx"), "docs"),
    (str(project_root / "README-使用说明.txt"), "."),
    (str(project_root / "测试记录表.md"), "."),
]

datas += collect_data_files("pyttsx3")
binaries = []
extra_hiddenimports = []

if importlib.util.find_spec("onnxruntime") is not None:
    ort_datas, ort_binaries, ort_hiddenimports = collect_all("onnxruntime")
    datas += ort_datas
    binaries += ort_binaries
    extra_hiddenimports += ort_hiddenimports + ["onnxruntime"]

a = Analysis(
    [str(project_root / "scripts" / "launcher.py")],
    pathex=[str(project_root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=backend_hiddenimports + uvicorn_hiddenimports + websockets_hiddenimports + ["cv2", "numpy"] + extra_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ElevatorMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ElevatorMonitor",
)
