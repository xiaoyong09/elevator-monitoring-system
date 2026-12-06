# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import runpy
root = Path(SPECPATH).resolve().parent
release_date = runpy.run_path(str(root / "scripts/video_pilot_release.py"))["RELEASE_DATE"]
a = Analysis([str(root / "scripts/video_pilot_installer.py")], pathex=[str(root)],
             binaries=[], datas=[(str(root / f"build/video-pilot-{release_date}/payload.zip"), ".")],
             hiddenimports=[], excludes=[], noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name=f"ElevatorMonitor-VideoPilot-{release_date}-setup",
          debug=False, strip=False, upx=False, console=True)
