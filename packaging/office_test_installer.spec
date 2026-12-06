# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import runpy
root = Path(SPECPATH).resolve().parent
key = runpy.run_path(str(root/'scripts/video_pilot_release.py'))['BUILD_KEY']
a = Analysis([str(root/'scripts/video_pilot_installer.py')],pathex=[str(root)],binaries=[],
             datas=[(str(root/f'build/office-test-{key}/payload.zip'),'.')],hiddenimports=[],excludes=[],noarchive=False,optimize=0)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,a.binaries,a.datas,[],name=f'ElevatorMonitor-OfficeTest-{key}-setup',
        debug=False,strip=False,upx=False,console=True)
