from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
from typing import Mapping


APP_NAME = "ElevatorMonitor"
APP_EXE_NAME = "ElevatorMonitor.exe"
PRODUCT_NAME_CN = "电梯监控系统"
DESKTOP_SHORTCUT_NAME = f"{PRODUCT_NAME_CN}.lnk"
INSTALL_MARKER_NAME = "current_install.json"
SKIP_GUARD_ENV = "ELEVATOR_MONITOR_SKIP_UPGRADE_GUARD"


@dataclass
class StartupGuardResult:
    blocked: bool = False
    lines: list[str] = field(default_factory=list)


def _normalize_path_text(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(os.fspath(path)))).rstrip("\\/")


def _same_path(left: Path | str, right: Path | str) -> bool:
    return _normalize_path_text(left) == _normalize_path_text(right)


def get_state_root() -> Path:
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return Path(local_appdata) / APP_NAME
    return Path.home() / f".{APP_NAME}"


def install_marker_path(state_root: Path | None = None) -> Path:
    return (state_root or get_state_root()) / INSTALL_MARKER_NAME


def read_install_marker(marker_path: Path | None = None) -> dict:
    path = marker_path or install_marker_path()
    if not path.exists():
        return {}

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}

    return payload if isinstance(payload, dict) else {}


def compute_file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_install_marker(
    target_dir: Path,
    *,
    installed_by: str,
    package_id: str = "",
    state_root: Path | None = None,
) -> Path:
    target_dir = target_dir.expanduser().resolve()
    marker_path = install_marker_path(state_root)
    marker_path.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "app_name": APP_NAME,
        "product_name": PRODUCT_NAME_CN,
        "install_dir": str(target_dir),
        "exe_path": str(target_dir / APP_EXE_NAME),
        "installed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "installed_by": installed_by,
    }
    if package_id:
        payload["package_id"] = package_id

    marker_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return marker_path


def _run_powershell_json(script: str, env: Mapping[str, str] | None = None) -> object:
    if os.name != "nt":
        return None

    process_env = os.environ.copy()
    if env:
        process_env.update(env)

    result = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        check=False,
        encoding="utf-8",
        errors="replace",
        env=process_env,
        text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None

    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return None


def resolve_desktop_shortcut(shortcut_name: str = DESKTOP_SHORTCUT_NAME) -> dict:
    script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"
$shell = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktop $env:ELEVATOR_MONITOR_SHORTCUT_NAME
if (Test-Path -LiteralPath $shortcutPath) {
    $shortcut = $shell.CreateShortcut($shortcutPath)
    [pscustomobject]@{
        path = $shortcutPath
        target_path = $shortcut.TargetPath
        working_directory = $shortcut.WorkingDirectory
    } | ConvertTo-Json -Compress
}
"""
    payload = _run_powershell_json(script, {"ELEVATOR_MONITOR_SHORTCUT_NAME": shortcut_name})
    return payload if isinstance(payload, dict) else {}


def find_stale_desktop_shortcuts(target_dir: Path) -> list[dict]:
    expected_exe = str(target_dir / APP_EXE_NAME)
    script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Continue"
function Normalize-PathText([string]$PathText) {
    if ([string]::IsNullOrWhiteSpace($PathText)) { return "" }
    try {
        return ([System.IO.Path]::GetFullPath($PathText)).TrimEnd([char[]]@("\", "/")).ToLowerInvariant()
    } catch {
        return $PathText.Trim().TrimEnd([char[]]@("\", "/")).ToLowerInvariant()
    }
}
$shell = New-Object -ComObject WScript.Shell
$expected = Normalize-PathText $env:ELEVATOR_MONITOR_EXPECTED_EXE
$desktopDirs = @(
    [Environment]::GetFolderPath("Desktop"),
    [Environment]::GetFolderPath("CommonDesktopDirectory")
) | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -Unique
$stale = @()
foreach ($desktopDir in $desktopDirs) {
    Get-ChildItem -LiteralPath $desktopDir -Filter "*.lnk" -ErrorAction SilentlyContinue | ForEach-Object {
        try {
            $shortcut = $shell.CreateShortcut($_.FullName)
            $target = [string]$shortcut.TargetPath
            if ([System.IO.Path]::GetFileName($target) -ieq "ElevatorMonitor.exe") {
                if ((Normalize-PathText $target) -ne $expected) {
                    $stale += [pscustomobject]@{
                        path = $_.FullName
                        target_path = $target
                        working_directory = $shortcut.WorkingDirectory
                    }
                }
            }
        } catch {
        }
    }
}
$stale | ConvertTo-Json -Compress
"""
    payload = _run_powershell_json(script, {"ELEVATOR_MONITOR_EXPECTED_EXE": expected_exe})
    if isinstance(payload, dict):
        return [payload]
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def evaluate_startup_guard(
    current_dir: Path,
    *,
    marker: Mapping[str, object],
    marker_path: Path,
    shortcut_info: Mapping[str, object] | None = None,
) -> StartupGuardResult:
    if not marker:
        return StartupGuardResult()

    lines: list[str] = []
    current_dir = current_dir.expanduser().resolve()
    expected_dir_text = str(marker.get("install_dir") or "").strip()
    expected_exe_text = str(marker.get("exe_path") or "").strip()

    if expected_dir_text:
        expected_dir = Path(expected_dir_text).expanduser()
        if expected_dir.exists():
            if not _same_path(current_dir, expected_dir):
                expected_exe = expected_exe_text or str(expected_dir / APP_EXE_NAME)
                lines.extend(
                    [
                        "[WARN] 检测到当前启动目录与最新安装记录不一致。",
                        f"[INFO] 当前启动目录: {current_dir}",
                        f"[INFO] 最新安装目录: {expected_dir}",
                        f"[INFO] 安装记录: {marker_path}",
                        "[FIX] 如需使用安装版，请双击桌面“电梯监控系统”快捷方式，或直接运行:",
                        f"      {expected_exe}",
                        "[INFO] 本次将继续启动当前目录，便于绿色版或临时联调包运行。",
                    ]
                )
        else:
            lines.extend(
                [
                    "[WARN] 安装记录指向的目录不存在，桌面图标可能需要修复。",
                    f"[INFO] 安装记录目录: {expected_dir}",
                    f"[INFO] 安装记录: {marker_path}",
                    "[FIX] 请重新运行安装包，安装器会刷新安装目录和桌面快捷方式。",
                ]
            )

    if shortcut_info and expected_exe_text:
        shortcut_target = str(shortcut_info.get("target_path") or "").strip()
        if shortcut_target and not _same_path(shortcut_target, expected_exe_text):
            lines.extend(
                [
                    "[WARN] 桌面快捷方式可能仍指向旧版本。",
                    f"[INFO] 快捷方式: {shortcut_info.get('path', '')}",
                    f"[INFO] 当前指向: {shortcut_target}",
                    f"[INFO] 应该指向: {expected_exe_text}",
                    "[FIX] 请重新运行安装包，或删除旧桌面图标后使用最新安装目录中的 ElevatorMonitor.exe。",
                ]
            )

    return StartupGuardResult(blocked=False, lines=lines)


def check_startup_guard(
    current_dir: Path,
    *,
    marker_path: Path | None = None,
    shortcut_info: Mapping[str, object] | None = None,
    check_shortcut: bool = True,
) -> StartupGuardResult:
    if os.environ.get(SKIP_GUARD_ENV) == "1":
        return StartupGuardResult()

    resolved_marker_path = marker_path or install_marker_path()
    marker = read_install_marker(resolved_marker_path)
    if shortcut_info is None and check_shortcut:
        shortcut_info = resolve_desktop_shortcut()

    return evaluate_startup_guard(
        current_dir,
        marker=marker,
        marker_path=resolved_marker_path,
        shortcut_info=shortcut_info,
    )


def run_startup_guard(current_dir: Path) -> int:
    result = check_startup_guard(current_dir)
    for line in result.lines:
        print(line)
    return 20 if result.blocked else 0


def print_stale_shortcut_warnings(target_dir: Path) -> None:
    stale_shortcuts = find_stale_desktop_shortcuts(target_dir)
    if not stale_shortcuts:
        return

    print("[WARN] 发现仍指向旧目录的桌面快捷方式。")
    for shortcut in stale_shortcuts:
        print(f"[WARN] 旧快捷方式: {shortcut.get('path', '')}")
        print(f"       当前指向: {shortcut.get('target_path', '')}")
    print("[FIX] 请删除这些旧图标，保留安装器刚创建的“电梯监控系统”快捷方式。")
