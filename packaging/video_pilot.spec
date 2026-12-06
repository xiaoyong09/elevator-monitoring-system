# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import importlib.util
import runpy
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path(SPECPATH).resolve().parent
release_date = runpy.run_path(str(root / "scripts/video_pilot_release.py"))["RELEASE_DATE"]
for module in ("websockets", "websockets.legacy.server", "uvicorn.protocols.websockets.websockets_impl"):
    if importlib.util.find_spec(module) is None:
        raise SystemExit(f"Required field WebSocket runtime is missing: {module}. Install requirements.txt before building.")
datas = [(str(root / "frontend/dist"), "frontend/dist"),
         (str(root / f"build/video-pilot-{release_date}/defaults/system.json"), "config"),
         (str(root / "assets/models"), "assets/models"),
         (str(root / "data/validation/video-only/bus.jpg"), "data/validation/video-only")]
datas += collect_data_files("pyttsx3")
hidden = collect_submodules("backend", filter=lambda name: not name.startswith("backend.tests"))
hidden += collect_submodules("uvicorn") + collect_submodules("websockets")
hidden += collect_submodules("wsproto")
hidden += ["cv2", "numpy", "pyttsx3.drivers.sapi5"]
a = Analysis([str(root / "scripts/video_pilot_launcher.py")], pathex=[str(root)],
             binaries=[], datas=datas, hiddenimports=hidden,
             excludes=["pytest", "torch", "tensorflow", "pandas", "matplotlib", "scipy", "IPython"],
             noarchive=False, optimize=0)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ElevatorMonitorVideoPilot",
          debug=False, strip=False, upx=False, console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ElevatorMonitorVideoPilot")
