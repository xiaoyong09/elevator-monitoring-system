"""Install only the isolated video pilot; never remove an existing directory."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile
from scripts.video_pilot_release import RELEASE, RUNTIME_NAME

APP_NAME = RUNTIME_NAME
EXE_NAME = "ElevatorMonitorVideoPilot.exe"


def install(payload: Path, target: Path) -> None:
    marker = target / "video-pilot-install.json"
    if target.exists() and any(target.iterdir()) and not marker.is_file():
        raise RuntimeError("Target is not an isolated pilot installation. Choose a NEW empty directory.")
    if marker.exists():
        if json.loads(marker.read_text(encoding="utf-8")).get("app") != APP_NAME:
            raise RuntimeError("Unexpected installation marker")
    with zipfile.ZipFile(payload) as archive:
        if EXE_NAME not in archive.namelist():
            raise RuntimeError("Invalid pilot payload")
        for item in archive.infolist():
            if not (target / item.filename).resolve().is_relative_to(target):
                raise RuntimeError("Unsafe payload path")
        target.mkdir(parents=True, exist_ok=True)
        archive.extractall(target)
    marker.write_text(json.dumps({"app": APP_NAME, "release": RELEASE}), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Install isolated pure video field pilot")
    parser.add_argument("--target-dir", type=Path)
    parser.add_argument("--no-launch", action="store_true")
    parser.add_argument("--no-shortcut", action="store_true")
    args = parser.parse_args()
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    target = (args.target_dir or Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / APP_NAME).resolve()
    try:
        install(root / "payload.zip", target)
        if not args.no_shortcut:
            # Pass paths as environment values: apostrophes/spaces do not become PowerShell code.
            env = dict(os.environ, VIDEO_PILOT_EXE=str(target / EXE_NAME), VIDEO_PILOT_DIR=str(target))
            command = ("$s = New-Object -ComObject WScript.Shell; "
                       "$p = Join-Path ([Environment]::GetFolderPath('Desktop')) '电梯监控-办公室联调.lnk'; "
                       "$l = $s.CreateShortcut($p); $l.TargetPath = $env:VIDEO_PILOT_EXE; "
                       "$l.WorkingDirectory = $env:VIDEO_PILOT_DIR; $l.Save()")
            powershell = Path(os.environ.get('SystemRoot', r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
            subprocess.run([str(powershell), "-NoProfile", "-Command", command], env=env, check=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(f"[OK] Installed: {target}", flush=True)
        if not args.no_launch:
            subprocess.Popen([str(target / EXE_NAME)], cwd=target,
                             creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return 0
    except Exception as exc:
        print(f"[FAIL] Installation failed: {exc}", flush=True)
        if sys.stdin.isatty():
            input("Press Enter to close...")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
