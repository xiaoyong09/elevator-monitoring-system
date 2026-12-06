from pathlib import Path
import json
import shutil
import sys
import uuid
import zipfile


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from scripts.installer_launcher import build_parser, extract_payload  # noqa: E402


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_extract_payload_preserves_runtime_state_when_reinstalling():
    temp_dir = make_test_dir("installer-preserve-runtime")
    payload_zip = temp_dir / "payload.zip"
    target_dir = temp_dir / "install" / "ElevatorMonitor"

    try:
        (target_dir / "config").mkdir(parents=True, exist_ok=True)
        (target_dir / "data").mkdir(parents=True, exist_ok=True)
        (target_dir / "logs").mkdir(parents=True, exist_ok=True)
        (target_dir / "config" / "system.json").write_text(
            '{"camera_count": 2, "auth_enabled": false, "operator_token": ""}\n',
            encoding="utf-8",
        )
        (target_dir / "data" / "elevator.db").write_text("existing-db", encoding="utf-8")
        (target_dir / "logs" / "audit.log").write_text("existing-log", encoding="utf-8")

        with zipfile.ZipFile(payload_zip, "w") as archive:
            archive.writestr("ElevatorMonitor.exe", "new-binary")
            archive.writestr("config/system.json", '{"camera_count": 0}\n')
            archive.writestr("README.txt", "new-package")

        extract_payload(payload_zip, target_dir)

        assert (target_dir / "ElevatorMonitor.exe").read_text(encoding="utf-8") == "new-binary"
        assert (target_dir / "README.txt").read_text(encoding="utf-8") == "new-package"
        config_payload = json.loads((target_dir / "config" / "system.json").read_text(encoding="utf-8"))
        assert config_payload["camera_count"] == 2
        assert config_payload["auth_enabled"] is True
        assert config_payload["operator_token"].strip()
        assert (target_dir / "data" / "elevator.db").read_text(encoding="utf-8") == "existing-db"
        assert (target_dir / "logs" / "audit.log").read_text(encoding="utf-8") == "existing-log"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_extract_payload_seeds_complete_sanitized_config_on_first_install():
    temp_dir = make_test_dir("installer-seed-runtime-config")
    payload_zip = temp_dir / "payload.zip"
    target_dir = temp_dir / "install" / "ElevatorMonitor"

    try:
        with zipfile.ZipFile(payload_zip, "w") as archive:
            archive.writestr("ElevatorMonitor.exe", "new-binary")
            archive.writestr(
                "_internal/config/system.json",
                "\ufeff"
                + json.dumps(
                    {
                        "db_path": "./data/elevator.db",
                        "log_path": "./logs",
                        "default_suspect_threshold": 90,
                        "operator_token": "",
                        "push_webhook": "",
                        "push_enabled": False,
                        "wechat_enabled": False,
                        "tts_enabled": False,
                        "ai_vision_enabled": False,
                    }
                ),
            )

        extract_payload(payload_zip, target_dir)

        config_payload = json.loads((target_dir / "config" / "system.json").read_text(encoding="utf-8"))
        assert config_payload["db_path"] == "./data/elevator.db"
        assert config_payload["log_path"] == "./logs"
        assert config_payload["default_suspect_threshold"] == 90
        assert config_payload["operator_token"].strip()
        assert config_payload["push_webhook"] == ""
        assert config_payload["push_enabled"] is False
        assert config_payload["wechat_enabled"] is False
        assert config_payload["tts_enabled"] is False
        assert config_payload["ai_vision_enabled"] is False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_installer_supports_side_effect_free_smoke_mode():
    args = build_parser().parse_args(["--no-launch", "--no-shortcut"])

    assert args.no_launch is True
    assert args.no_shortcut is True
