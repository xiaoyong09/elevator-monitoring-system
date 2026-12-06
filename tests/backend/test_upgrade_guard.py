import json
from pathlib import Path
import shutil
import sys
import uuid


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from scripts.upgrade_guard import (  # noqa: E402
    APP_EXE_NAME,
    check_startup_guard,
    write_install_marker,
)


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_write_install_marker_records_latest_install_dir():
    temp_dir = make_test_dir("upgrade-marker")
    target_dir = temp_dir / "Programs" / "ElevatorMonitor"
    state_root = temp_dir / "runtime"
    target_dir.mkdir(parents=True, exist_ok=True)

    try:
        marker_path = write_install_marker(
            target_dir,
            installed_by="test",
            package_id="payload-sha256:test",
            state_root=state_root,
        )
        payload = json.loads(marker_path.read_text(encoding="utf-8"))

        assert payload["app_name"] == "ElevatorMonitor"
        assert payload["install_dir"] == str(target_dir.resolve())
        assert payload["exe_path"] == str(target_dir.resolve() / APP_EXE_NAME)
        assert payload["installed_by"] == "test"
        assert payload["package_id"] == "payload-sha256:test"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_startup_guard_warns_but_allows_different_runtime_directory():
    temp_dir = make_test_dir("upgrade-old-dir")
    latest_dir = temp_dir / "latest" / "ElevatorMonitor"
    old_dir = temp_dir / "old" / "ElevatorMonitor"
    state_root = temp_dir / "runtime"
    latest_dir.mkdir(parents=True, exist_ok=True)
    old_dir.mkdir(parents=True, exist_ok=True)

    try:
        marker_path = write_install_marker(latest_dir, installed_by="test", state_root=state_root)

        result = check_startup_guard(old_dir, marker_path=marker_path, check_shortcut=False)

        assert result.blocked is False
        assert any("当前启动目录与最新安装记录不一致" in line for line in result.lines)
        assert any("继续启动当前目录" in line for line in result.lines)
        assert any(str(latest_dir.resolve()) in line for line in result.lines)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_startup_guard_warns_when_desktop_shortcut_points_to_old_exe():
    temp_dir = make_test_dir("upgrade-old-shortcut")
    latest_dir = temp_dir / "latest" / "ElevatorMonitor"
    old_dir = temp_dir / "old" / "ElevatorMonitor"
    state_root = temp_dir / "runtime"
    latest_dir.mkdir(parents=True, exist_ok=True)
    old_dir.mkdir(parents=True, exist_ok=True)

    try:
        marker_path = write_install_marker(latest_dir, installed_by="test", state_root=state_root)
        shortcut_info = {
            "path": str(temp_dir / "Desktop" / "电梯监控系统.lnk"),
            "target_path": str(old_dir / APP_EXE_NAME),
            "working_directory": str(old_dir),
        }

        result = check_startup_guard(latest_dir, marker_path=marker_path, shortcut_info=shortcut_info)

        assert result.blocked is False
        assert any("桌面快捷方式" in line for line in result.lines)
        assert any(str(old_dir / APP_EXE_NAME) in line for line in result.lines)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
