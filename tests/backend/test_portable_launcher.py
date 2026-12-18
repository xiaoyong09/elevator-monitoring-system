import json
from pathlib import Path
import shutil
import sys
import uuid


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from scripts.launcher import (  # noqa: E402
    build_default_runtime_config,
    choose_runtime_root,
    copy_default_config_if_missing,
    get_resource_root,
    migrate_legacy_runtime_state,
    pick_available_port,
    sanitize_runtime_config,
    supervise_server,
    wait_for_health,
)


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_choose_runtime_root_prefers_app_dir_when_writable():
    app_dir = Path("C:/portable-app")

    runtime_root = choose_runtime_root(app_dir, app_dir_writable=True)

    assert runtime_root == app_dir


def test_choose_runtime_root_falls_back_to_localappdata_when_app_dir_not_writable(monkeypatch):
    app_dir = Path("C:/portable-app")
    local_dir = Path("C:/Users/Test/AppData/Local")
    monkeypatch.setenv("LOCALAPPDATA", str(local_dir))

    runtime_root = choose_runtime_root(app_dir, app_dir_writable=False)

    assert runtime_root == local_dir / "ElevatorMonitor"


def test_choose_runtime_root_prefers_localappdata_for_frozen_build(monkeypatch):
    app_dir = Path("C:/Users/Test/AppData/Local/Programs/ElevatorMonitor")
    local_dir = Path("C:/Users/Test/AppData/Local")
    monkeypatch.setenv("LOCALAPPDATA", str(local_dir))

    runtime_root = choose_runtime_root(app_dir, app_dir_writable=True, prefer_user_data=True)

    assert runtime_root == local_dir / "ElevatorMonitor"


def test_pick_available_port_moves_to_next_available_when_default_is_taken():
    port = pick_available_port(8000, is_port_open=lambda candidate: candidate != 8000)

    assert port == 8001


def test_packaged_runtime_defaults_enable_write_protection_with_operator_token():
    payload = build_default_runtime_config()

    assert payload["auth_enabled"] is True
    assert payload["operator_token"].strip()
    assert payload["default_suspect_threshold"] == 90
    assert payload["default_tip_time"] == 20


def test_packaged_runtime_generates_a_unique_operator_token_per_installation():
    first = build_default_runtime_config()
    second = build_default_runtime_config()

    assert first["operator_token"] != second["operator_token"]


def test_wait_for_health_uses_no_proxy_opener(monkeypatch):
    calls = []

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class FakeOpener:
        def open(self, url, timeout):
            calls.append({"url": url, "timeout": timeout})
            return FakeResponse()

    def fake_proxy_handler(config):
        calls.append({"proxy_config": config})
        return "proxy-handler"

    def fake_build_opener(handler):
        calls.append({"handler": handler})
        return FakeOpener()

    monkeypatch.setattr("scripts.launcher.ProxyHandler", fake_proxy_handler)
    monkeypatch.setattr("scripts.launcher.build_opener", fake_build_opener)

    assert wait_for_health("http://127.0.0.1:8000/health", timeout_seconds=1) is True
    assert calls[0] == {"proxy_config": {}}
    assert calls[1] == {"handler": "proxy-handler"}
    assert calls[2]["url"] == "http://127.0.0.1:8000/health"


def test_supervise_server_restarts_when_backend_thread_exits():
    starts = []
    sleeps = []
    restarts = []

    def fake_run_server():
        starts.append(len(starts) + 1)

    def should_continue():
        return len(starts) < 3

    exit_code = supervise_server(
        fake_run_server,
        should_continue=should_continue,
        sleep_fn=sleeps.append,
        poll_interval_seconds=0.01,
        restart_delay_seconds=0.25,
        on_restart=lambda attempt, error: restarts.append((attempt, error)),
    )

    assert exit_code == 0
    assert starts == [1, 2, 3]
    assert sleeps == [0.25, 0.25]
    assert restarts == [(1, None), (2, None)]


def test_copy_default_config_if_missing_copies_template():
    temp_dir = make_test_dir("portable-template")
    source_root = temp_dir / "bundle"
    runtime_root = temp_dir / "runtime"
    source_config = source_root / "config" / "system.json"
    runtime_config = runtime_root / "config" / "system.json"
    source_config.parent.mkdir(parents=True, exist_ok=True)
    source_config.write_text(
        json.dumps(
            {
                "db_path": "C:/Users/Administrator/Desktop/电梯监控系统/build/pytest-temp/template/source.db",
                "log_path": "./logs",
                "enable_voice": True,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    try:
        copied_path = copy_default_config_if_missing(source_root=source_root, runtime_root=runtime_root)
        payload = json.loads(runtime_config.read_text(encoding="utf-8"))

        assert copied_path == runtime_config
        assert payload["db_path"] == "./data/elevator.db"
        assert payload["log_path"] == "./logs"
        assert payload["enable_voice"] is True
        assert payload["auth_enabled"] is True
        assert payload["operator_token"].strip()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_get_resource_root_prefers_internal_dir_for_frozen_build(monkeypatch):
    app_dir = Path("C:/portable/ElevatorMonitor")
    internal_dir = app_dir / "_internal"

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app_dir / "ElevatorMonitor.exe"))
    monkeypatch.delenv("ELEVATOR_MONITOR_RESOURCE_ROOT", raising=False)

    def fake_exists(path_self):
        return path_self == internal_dir

    monkeypatch.setattr(Path, "exists", fake_exists)

    assert get_resource_root() == internal_dir


def test_sanitize_runtime_config_rewrites_dev_only_storage_paths():
    temp_dir = make_test_dir("portable-sanitize")
    runtime_root = temp_dir / "runtime"
    config_path = runtime_root / "config" / "system.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        (
            "{\n"
            '  "db_path": "C:\\\\Users\\\\Administrator\\\\Desktop\\\\电梯监控系统\\\\build\\\\pytest-temp\\\\case\\\\broken.db",\n'
            '  "log_path": "C:\\\\Users\\\\Administrator\\\\Desktop\\\\电梯监控系统\\\\logs",\n'
            '  "enable_voice": true\n'
            "}\n"
        ),
        encoding="utf-8",
    )

    try:
        changed = sanitize_runtime_config(
            config_path=config_path,
            runtime_root=runtime_root,
            source_root=Path("C:/Users/Administrator/Desktop/电梯监控系统"),
        )

        payload = config_path.read_text(encoding="utf-8")

        assert changed is True
        assert '"db_path": "./data/elevator.db"' in payload
        assert '"log_path": "./logs"' in payload
        assert '"enable_voice": true' in payload
        assert '"auth_enabled": true' in payload
        assert '"operator_token": "' in payload
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_sanitize_runtime_config_hardens_unprotected_field_config():
    temp_dir = make_test_dir("portable-secure-default")
    runtime_root = temp_dir / "runtime"
    config_path = runtime_root / "config" / "system.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        (
            "{\n"
            '  "auth_enabled": false,\n'
            '  "operator_token": "",\n'
            '  "db_path": "./data/elevator.db"\n'
            "}\n"
        ),
        encoding="utf-8",
    )

    try:
        changed = sanitize_runtime_config(
            config_path=config_path,
            runtime_root=runtime_root,
            source_root=temp_dir / "bundle",
        )

        payload = json.loads(config_path.read_text(encoding="utf-8"))

        assert changed is True
        assert payload["auth_enabled"] is True
        assert payload["operator_token"].strip()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_sanitize_runtime_config_allows_explicit_development_open_write(monkeypatch):
    temp_dir = make_test_dir("portable-dev-open-write")
    runtime_root = temp_dir / "runtime"
    config_path = runtime_root / "config" / "system.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        (
            "{\n"
            '  "auth_enabled": true,\n'
            '  "operator_token": "field-token-for-tests",\n'
            '  "db_path": "./data/elevator.db"\n'
            "}\n"
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ELEVATOR_MONITOR_ALLOW_OPEN_WRITE", "1")

    try:
        changed = sanitize_runtime_config(
            config_path=config_path,
            runtime_root=runtime_root,
            source_root=temp_dir / "bundle",
        )

        payload = json.loads(config_path.read_text(encoding="utf-8"))

        assert changed is True
        assert payload["auth_enabled"] is False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_sanitize_runtime_config_does_not_persist_dev_open_write_without_env(monkeypatch):
    temp_dir = make_test_dir("portable-dev-env-scoped")
    runtime_root = temp_dir / "runtime"
    config_path = runtime_root / "config" / "system.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        (
            "{\n"
            '  "auth_enabled": false,\n'
            '  "operator_token": "",\n'
            '  "db_path": "./data/elevator.db"\n'
            "}\n"
        ),
        encoding="utf-8",
    )

    try:
        monkeypatch.setenv("ELEVATOR_MONITOR_ALLOW_OPEN_WRITE", "1")
        sanitize_runtime_config(
            config_path=config_path,
            runtime_root=runtime_root,
            source_root=temp_dir / "bundle",
        )
        monkeypatch.delenv("ELEVATOR_MONITOR_ALLOW_OPEN_WRITE", raising=False)

        changed = sanitize_runtime_config(
            config_path=config_path,
            runtime_root=runtime_root,
            source_root=temp_dir / "bundle",
        )
        payload = json.loads(config_path.read_text(encoding="utf-8"))

        assert changed is True
        assert payload["auth_enabled"] is True
        assert payload["operator_token"].strip()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_migrate_legacy_runtime_state_copies_existing_install_data_without_overwriting():
    temp_dir = make_test_dir("portable-migrate-runtime")
    app_dir = temp_dir / "installed-app"
    runtime_root = temp_dir / "runtime"
    legacy_config = app_dir / "config" / "system.json"
    legacy_db = app_dir / "data" / "elevator.db"
    legacy_log = app_dir / "logs" / "audit.log"

    legacy_config.parent.mkdir(parents=True, exist_ok=True)
    legacy_db.parent.mkdir(parents=True, exist_ok=True)
    legacy_log.parent.mkdir(parents=True, exist_ok=True)
    legacy_config.write_text('{"db_path": "./data/elevator.db"}\n', encoding="utf-8")
    legacy_db.write_text("legacy-db", encoding="utf-8")
    legacy_log.write_text("legacy-log", encoding="utf-8")

    try:
        migrated = migrate_legacy_runtime_state(app_dir=app_dir, runtime_root=runtime_root)

        assert migrated is True
        assert (runtime_root / "config" / "system.json").read_text(encoding="utf-8") == '{"db_path": "./data/elevator.db"}\n'
        assert (runtime_root / "data" / "elevator.db").read_text(encoding="utf-8") == "legacy-db"
        assert (runtime_root / "logs" / "audit.log").read_text(encoding="utf-8") == "legacy-log"

        (runtime_root / "data" / "elevator.db").write_text("runtime-db", encoding="utf-8")
        legacy_db.write_text("changed-legacy-db", encoding="utf-8")

        migrated_again = migrate_legacy_runtime_state(app_dir=app_dir, runtime_root=runtime_root)

        assert migrated_again is False
        assert (runtime_root / "data" / "elevator.db").read_text(encoding="utf-8") == "runtime-db"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_sanitize_runtime_config_syncs_bundled_models_and_heals_missing_model_path():
    temp_dir = make_test_dir("portable-sync-models")
    source_root = temp_dir / "bundle"
    runtime_root = temp_dir / "runtime"
    bundled_yolo = source_root / "assets" / "models" / "yolov8n.onnx"
    bundled_smoking = source_root / "assets" / "models" / "smoking" / "smoking.onnx"
    bundled_yolo.parent.mkdir(parents=True, exist_ok=True)
    bundled_smoking.parent.mkdir(parents=True, exist_ok=True)
    bundled_yolo.write_bytes(b"yolo-onnx")
    bundled_smoking.write_bytes(b"smoking-onnx")

    config_path = runtime_root / "config" / "system.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(
            {
                "db_path": "./data/elevator.db",
                "log_path": "./logs",
                "ai_vision_enabled": False,
                "ai_vision_input_size": 320,
                "ai_vision_model_path": "./assets/models/yolo11n.onnx",
            }
        ),
        encoding="utf-8",
    )

    try:
        changed = sanitize_runtime_config(
            config_path=config_path,
            runtime_root=runtime_root,
            source_root=source_root,
        )

        payload = json.loads(config_path.read_text(encoding="utf-8"))
        expected_yolo = (runtime_root / "assets" / "models" / "yolov8n.onnx").resolve()
        expected_smoking = (runtime_root / "assets" / "models" / "smoking" / "smoking.onnx").resolve()

        assert changed is True
        assert expected_yolo.is_file()
        assert expected_smoking.is_file()
        assert payload["ai_vision_enabled"] is True
        assert payload["ai_vision_input_size"] == 640
        assert payload["ai_vision_runtime"] == "auto"
        assert Path(payload["ai_vision_model_path"]).resolve() == expected_yolo
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
