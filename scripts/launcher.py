from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import threading
import time
from urllib.request import ProxyHandler, build_opener
import webbrowser

import uvicorn

try:
    from scripts.field_security_config import apply_write_protection_defaults
    from scripts.upgrade_guard import run_startup_guard
except ModuleNotFoundError:  # Allows `python scripts/launcher.py` from the repo root.
    from field_security_config import apply_write_protection_defaults
    from upgrade_guard import run_startup_guard


APP_NAME = "ElevatorMonitor"
RUNTIME_STATE_DIRECTORIES = ("config", "data", "logs", "backups")


def build_default_runtime_config() -> dict:
    defaults = {
        "host": "0.0.0.0",
        "port": 8000,
        "debug": False,
        "db_path": "./data/elevator.db",
        "stream_buffer_size": 1,
        "stream_timeout": 30,
        "enable_voice": False,
        "enable_push": False,
        "alarm_cooldown": 120,
        "tts_enabled": False,
        "tts_engine": "pyttsx3",
        "voice_volume": 0.8,
        "push_webhook": "",
        "push_enabled": False,
        "wechat_enabled": False,
        "wechat_app_id": "",
        "wechat_app_secret": "",
        "wechat_template_id_trap": "",
        "wechat_template_id_door_block": "",
        "wechat_validation_status": "never",
        "wechat_validation_error": "",
        "wechat_validated_at": "",
        "log_level": "INFO",
        "log_path": "./logs",
        "log_max_size": 100,
        "frontend_port": 3000,
        "auth_enabled": True,
        "operator_token": "",
        "default_suspect_threshold": 90,
        "default_tip_time": 20,
        "default_door_block_time": 60,
        "default_door_stable_time": 3,
        "default_door_variance": 500.0,
        "default_flow_threshold": 0.5,
        "default_consecutive_frames": 5,
    }
    apply_write_protection_defaults(defaults)
    return defaults


def _runtime_config_text(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _normalize_path_text(path: Path | str) -> str:
    return str(Path(path)).replace("/", "\\").lower()


def _is_path_parent_writable(target_path: Path) -> bool:
    probe_dir = target_path if target_path.suffix == "" else target_path.parent
    return is_directory_writable(probe_dir)


def _is_unsafe_runtime_storage_path(path_value: str, runtime_root: Path, source_root: Path) -> bool:
    raw = str(path_value or "").strip()
    if not raw:
        return True

    candidate = Path(raw)
    if not candidate.is_absolute():
        return False

    normalized = _normalize_path_text(candidate)
    runtime_text = _normalize_path_text(runtime_root.resolve())
    source_text = _normalize_path_text(source_root.resolve())
    markers = (
        "pytest-temp",
        "\\build\\",
        "\\dist\\",
        "\\_internal\\config\\system.json",
    )

    if normalized == runtime_text or normalized.startswith(runtime_text + "\\"):
        return False
    if normalized == source_text or normalized.startswith(source_text + "\\"):
        return True
    if any(marker in normalized for marker in markers):
        return True
    if not _is_path_parent_writable(candidate):
        return True
    return False


def sync_bundled_models(source_root: Path, runtime_root: Path) -> Optional[Path]:
    source_models = source_root / "assets" / "models"
    runtime_models = runtime_root / "assets" / "models"
    if source_models.is_dir():
        _copy_missing_items(source_models, runtime_models)

    for candidate in (
        runtime_models / "yolov8n.onnx",
        source_models / "yolov8n.onnx",
    ):
        if candidate.is_file():
            return candidate.resolve()
    return None


def sanitize_runtime_config(config_path: Path, runtime_root: Path, source_root: Path) -> bool:
    defaults = build_default_runtime_config()
    payload = {}

    if config_path.exists():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8-sig"))
            if isinstance(loaded, dict):
                payload = loaded
        except (json.JSONDecodeError, OSError):
            payload = {}

    sanitized = {**defaults, **payload}
    changed = sanitized != payload
    changed = apply_write_protection_defaults(sanitized) or changed

    safe_paths = {
        "db_path": defaults["db_path"],
        "log_path": defaults["log_path"],
    }
    for key, fallback in safe_paths.items():
        if _is_unsafe_runtime_storage_path(str(sanitized.get(key, "")), runtime_root, source_root):
            if sanitized.get(key) != fallback:
                sanitized[key] = fallback
                changed = True

    bundled_model = sync_bundled_models(source_root, runtime_root)
    if bundled_model is not None:
        existing_raw = str(sanitized.get("ai_vision_model_path") or "").strip()
        existing_valid = False
        resolved_existing = None
        if existing_raw:
            candidate = Path(existing_raw)
            if candidate.is_file():
                existing_valid = True
            elif not candidate.is_absolute() and (runtime_root / candidate).is_file():
                existing_valid = True
                resolved_existing = (runtime_root / candidate).resolve()

        if not existing_valid:
            sanitized["ai_vision_model_path"] = str(bundled_model)
            sanitized["ai_vision_enabled"] = True
            changed = True
        elif resolved_existing is not None and str(resolved_existing) != existing_raw:
            sanitized["ai_vision_model_path"] = str(resolved_existing)
            changed = True

        active_model_name = Path(str(sanitized.get("ai_vision_model_path") or "")).name.lower()
        if active_model_name == "yolov8n.onnx" and sanitized.get("ai_vision_input_size") in (None, "", 320):
            sanitized["ai_vision_input_size"] = 640
            changed = True
        if "ai_vision_runtime" not in sanitized:
            sanitized["ai_vision_runtime"] = "auto"
            changed = True
        if "ai_vision_pool_size" not in sanitized:
            sanitized["ai_vision_pool_size"] = 0
            changed = True

    if changed or not config_path.exists():
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(_runtime_config_text(sanitized), encoding="utf-8")

    return changed


def get_source_root() -> Path:
    return Path(__file__).resolve().parents[1]


def get_resource_root() -> Path:
    env_root = os.environ.get("ELEVATOR_MONITOR_RESOURCE_ROOT")
    if env_root:
        return Path(env_root).resolve()

    if getattr(sys, "frozen", False):
        app_dir = Path(sys.executable).resolve().parent
        internal_dir = app_dir / "_internal"
        return internal_dir if internal_dir.exists() else app_dir

    return get_source_root()


def is_directory_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, delete=True):
            return True
    except Exception:
        return False


def resolve_persistent_data_root(app_name: str = APP_NAME) -> Path:
    env_dir = str(os.environ.get("ELEVATOR_MONITOR_DATA_DIR") or "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()

    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        return (Path(local_appdata) / app_name).resolve()

    return (Path.home() / f".{app_name}").resolve()


def _fallback_runtime_root() -> Path:
    return resolve_persistent_data_root(APP_NAME)


def choose_runtime_root(
    app_dir: Path,
    app_dir_writable: bool | None = None,
    *,
    prefer_user_data: bool = False,
) -> Path:
    if str(os.environ.get("ELEVATOR_MONITOR_DATA_DIR") or "").strip():
        return resolve_persistent_data_root(APP_NAME)

    if prefer_user_data:
        return _fallback_runtime_root()

    writable = is_directory_writable(app_dir) if app_dir_writable is None else app_dir_writable
    if writable:
        return app_dir

    return _fallback_runtime_root()


def resolve_active_frontend_dist(resource_root: Path, runtime_root: Path) -> Path:
    override_dist = runtime_root / "hot_updates" / "frontend" / "active"
    if (override_dist / "index.html").is_file():
        return override_dist
    return resource_root / "frontend" / "dist"


def ensure_runtime_directories(runtime_root: Path) -> dict[str, Path]:
    paths = {
        "root": runtime_root,
        "config": runtime_root / "config",
        "data": runtime_root / "data",
        "logs": runtime_root / "logs",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def _copy_missing_items(source_path: Path, target_path: Path) -> bool:
    if not source_path.exists():
        return False

    copied = False
    if source_path.is_dir():
        target_path.mkdir(parents=True, exist_ok=True)
        for item in source_path.iterdir():
            destination = target_path / item.name
            if destination.exists():
                continue
            if item.is_dir():
                shutil.copytree(item, destination)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, destination)
            copied = True
        return copied

    if not target_path.exists():
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target_path)
        copied = True

    return copied


def migrate_legacy_runtime_state(app_dir: Path, runtime_root: Path) -> bool:
    try:
        if app_dir.resolve() == runtime_root.resolve():
            return False
    except FileNotFoundError:
        return False

    if not app_dir.exists():
        return False

    migrated = False
    for name in RUNTIME_STATE_DIRECTORIES:
        migrated = _copy_missing_items(app_dir / name, runtime_root / name) or migrated
    return migrated


def copy_default_config_if_missing(source_root: Path, runtime_root: Path) -> Path:
    runtime_config = runtime_root / "config" / "system.json"
    if runtime_config.exists():
        sanitize_runtime_config(runtime_config, runtime_root=runtime_root, source_root=source_root)
        return runtime_config

    runtime_config.parent.mkdir(parents=True, exist_ok=True)
    source_config = source_root / "config" / "system.json"

    if source_config.exists():
        shutil.copy2(source_config, runtime_config)
    else:
        runtime_config.write_text(_runtime_config_text(build_default_runtime_config()), encoding="utf-8")

    sanitize_runtime_config(runtime_config, runtime_root=runtime_root, source_root=source_root)

    return runtime_config


def is_port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def pick_available_port(start_port: int, is_port_open=is_port_open, search_span: int = 20) -> int:
    for candidate in range(start_port, start_port + search_span + 1):
        if is_port_open(candidate):
            return candidate
    raise RuntimeError(f"No available localhost port found in range starting at {start_port}")


def wait_for_health(url: str, timeout_seconds: float = 20.0) -> bool:
    deadline = time.time() + timeout_seconds
    opener = build_opener(ProxyHandler({}))
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=2) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
            continue
    return False


def open_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def build_runtime_environment(resource_root: Path, runtime_root: Path, port: int) -> dict[str, str]:
    frontend_dist = resource_root / "frontend" / "dist"
    config_path = runtime_root / "config" / "system.json"
    return {
        "ELEVATOR_MONITOR_RESOURCE_ROOT": str(resource_root),
        "ELEVATOR_MONITOR_RUNTIME_ROOT": str(runtime_root),
        "ELEVATOR_MONITOR_CONFIG_PATH": str(config_path),
        "ELEVATOR_MONITOR_FRONTEND_DIST": str(frontend_dist),
        "PORT": str(port),
        "HOST": "127.0.0.1",
    }


def _run_server(host: str, port: int):
    # Fail visibly if the frozen package is incomplete instead of serving HTTP
    # while silently rejecting every alarm/monitor WebSocket upgrade.
    import uvicorn.protocols.websockets.websockets_impl
    from backend.main import app

    uvicorn.run(app, host=host, port=port, reload=False, log_level="info", ws="websockets")


def start_server_thread(run_server):
    error_holder = {"error": None}

    def run_with_error_capture():
        try:
            run_server()
        except BaseException as exc:
            error_holder["error"] = exc
            raise

    server_thread = threading.Thread(target=run_with_error_capture, daemon=True)
    server_thread.start()
    return server_thread, error_holder


def supervise_server(
    run_server,
    *,
    should_continue=None,
    sleep_fn=time.sleep,
    poll_interval_seconds: float = 0.5,
    restart_delay_seconds: float = 2.0,
    on_restart=None,
    initial_thread=None,
    initial_error_holder=None,
) -> int:
    if should_continue is None:
        should_continue = lambda: True

    restart_attempt = 0
    server_thread = initial_thread
    error_holder = initial_error_holder

    while should_continue():
        if server_thread is None:
            server_thread, error_holder = start_server_thread(run_server)

        while server_thread.is_alive() and should_continue():
            server_thread.join(timeout=poll_interval_seconds)

        if server_thread.is_alive() or not should_continue():
            return 0

        restart_attempt += 1
        if on_restart:
            on_restart(restart_attempt, error_holder.get("error") if error_holder else None)
        sleep_fn(restart_delay_seconds)
        server_thread = None
        error_holder = None

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Portable launcher for ElevatorMonitor.")
    parser.add_argument("--host", default="127.0.0.1", help="host to bind the local server")
    parser.add_argument("--port", type=int, default=8000, help="preferred local port")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    resource_root = get_resource_root()
    app_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else get_source_root()
    guard_exit_code = run_startup_guard(app_dir)
    if guard_exit_code:
        return guard_exit_code

    runtime_root = choose_runtime_root(app_dir, prefer_user_data=getattr(sys, "frozen", False))
    ensure_runtime_directories(runtime_root)
    migrate_legacy_runtime_state(app_dir, runtime_root)
    copy_default_config_if_missing(resource_root, runtime_root)

    port = pick_available_port(args.port)
    os.environ.update(build_runtime_environment(resource_root, runtime_root, port))

    server_thread, error_holder = start_server_thread(lambda: _run_server(args.host, port))

    health_url = f"http://{args.host}:{port}/health"
    app_url = f"http://{args.host}:{port}"

    if not wait_for_health(health_url):
        print(f"[FAIL] Service did not become healthy: {health_url}")
        print(f"[INFO] Runtime root: {runtime_root}")
        return 1

    print(f"[OK] Service started: {app_url}")
    print(f"[INFO] Runtime root: {runtime_root}")

    if not args.no_browser:
        if open_browser(app_url):
            print("[OK] Default browser opened.")
        else:
            print(f"[WARN] Could not open browser automatically. Open manually: {app_url}")

    stop_requested = threading.Event()

    def should_continue() -> bool:
        return not stop_requested.is_set()

    def log_restart(attempt: int, error) -> None:
        if error is None:
            reason = "without a Python exception"
        else:
            reason = repr(error)
        print(f"[WARN] Backend service stopped ({reason}). Restarting in 2s. Attempt {attempt}.")

    try:
        return supervise_server(
            lambda: _run_server(args.host, port),
            should_continue=should_continue,
            on_restart=log_restart,
            initial_thread=server_thread,
            initial_error_holder=error_holder,
        )
    except KeyboardInterrupt:
        stop_requested.set()
        print("\n[INFO] Stopping launcher.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
