# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path


project_root = Path(SPECPATH).resolve().parent
payload_zip = project_root / "build" / "installer-stage" / "payload.zip"

if not payload_zip.exists():
    raise SystemExit(f"Installer payload not found: {payload_zip}")

datas = [
    (str(payload_zip), "."),
]

a = Analysis(
    [str(project_root / "scripts" / "installer_launcher.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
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
    a.binaries,
    a.datas,
    [],
    name="ElevatorMonitor-win-x64-setup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
