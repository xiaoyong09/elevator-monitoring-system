from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

try:
    from scripts.field_security_config import harden_runtime_config_file
    from scripts.upgrade_guard import (
        compute_file_sha256,
        print_stale_shortcut_warnings,
        write_install_marker,
    )
except ModuleNotFoundError:  # Allows `python scripts/installer_launcher.py` from the repo root.
    from field_security_config import harden_runtime_config_file
    from upgrade_guard import compute_file_sha256, print_stale_shortcut_warnings, write_install_marker


APP_NAME = "ElevatorMonitor"
RUNTIME_STATE_DIRS = ("config", "data", "logs", "backups")


def get_resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parents[1]


def resolve_target_dir(custom_target: str = "") -> Path:
    if custom_target:
        return Path(custom_target).expanduser().resolve()
    local_appdata = Path.home()
    if "LOCALAPPDATA" in os.environ:
        local_appdata = Path(os.environ["LOCALAPPDATA"])
    return local_appdata / "Programs" / APP_NAME


def _copy_path(source_path: Path, target_path: Path) -> None:
    if source_path.is_dir():
        shutil.copytree(source_path, target_path)
        return

    target_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_path, target_path)


def _backup_runtime_state(target_dir: Path) -> Path | None:
    if not target_dir.exists():
        return None

    backup_root = Path(tempfile.mkdtemp(prefix="elevator-monitor-installer-"))
    preserved = False
    for name in RUNTIME_STATE_DIRS:
        source_path = target_dir / name
        if not source_path.exists():
            continue
        _copy_path(source_path, backup_root / name)
        preserved = True

    if preserved:
        return backup_root

    shutil.rmtree(backup_root, ignore_errors=True)
    return None


def _restore_runtime_state(backup_root: Path | None, target_dir: Path) -> None:
    if backup_root is None or not backup_root.exists():
        return

    try:
        for name in RUNTIME_STATE_DIRS:
            source_path = backup_root / name
            if not source_path.exists():
                continue

            target_path = target_dir / name
            if target_path.exists():
                if target_path.is_dir():
                    shutil.rmtree(target_path)
                else:
                    target_path.unlink()
            _copy_path(source_path, target_path)
    finally:
        shutil.rmtree(backup_root, ignore_errors=True)


def extract_payload(payload_zip: Path, target_dir: Path) -> None:
    backup_root = _backup_runtime_state(target_dir)
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(payload_zip, "r") as archive:
        archive.extractall(target_dir)
    _restore_runtime_state(backup_root, target_dir)

    # A newly installed portable payload keeps its immutable defaults under
    # _internal. Copy those sanitized defaults to the writable runtime root
    # before generating the machine-specific operator token. Existing runtime
    # configuration is restored above and must remain untouched on upgrades.
    runtime_config = target_dir / "config" / "system.json"
    packaged_config = target_dir / "_internal" / "config" / "system.json"
    if not runtime_config.exists() and packaged_config.exists():
        runtime_config.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(packaged_config, runtime_config)
    harden_runtime_config_file(runtime_config)


def create_desktop_shortcut(target_dir: Path) -> None:
    exe_path = target_dir / "ElevatorMonitor.exe"
    if not exe_path.exists():
        return
    command = (
        "$shell = New-Object -ComObject WScript.Shell; "
        "$desktop = [Environment]::GetFolderPath('Desktop'); "
        "$shortcut = $shell.CreateShortcut((Join-Path $desktop '电梯监控系统.lnk')); "
        f"$shortcut.TargetPath = '{exe_path}'; "
        f"$shortcut.WorkingDirectory = '{target_dir}'; "
        f"$shortcut.IconLocation = '{exe_path}'; "
        "$shortcut.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
        check=False,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Installer launcher for ElevatorMonitor.")
    parser.add_argument("--target-dir", default="", help="custom installation directory")
    parser.add_argument("--no-launch", action="store_true", help="do not launch the app after installation")
    parser.add_argument("--no-shortcut", action="store_true", help="do not create a desktop shortcut")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    resource_root = get_resource_root()
    payload_zip = resource_root / "payload.zip"
    if not payload_zip.exists():
        print("[FAIL] payload.zip not found in installer bundle.")
        return 1

    target_dir = resolve_target_dir(args.target_dir)
    package_id = f"payload-sha256:{compute_file_sha256(payload_zip)}"
    extract_payload(payload_zip, target_dir)
    marker_path = write_install_marker(
        target_dir,
        installed_by="installer_launcher.py",
        package_id=package_id,
    )
    if not args.no_shortcut:
        create_desktop_shortcut(target_dir)
    print_stale_shortcut_warnings(target_dir)

    print(f"[OK] Installation completed: {target_dir}")
    print(f"[INFO] Install marker: {marker_path}")

    if not args.no_launch:
        exe_path = target_dir / "ElevatorMonitor.exe"
        if exe_path.exists():
            subprocess.Popen([str(exe_path)])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
