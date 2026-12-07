"""Isolated field pilot: bundled model, real startup check, local reports."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import zipfile
import multiprocessing

# PyInstaller must dispatch its multiprocessing child before parsing app flags.
if __name__ == '__main__':
    multiprocessing.freeze_support()

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import launcher
from scripts.video_model_check import check_model
from scripts.video_pilot_release import RELEASE, RUNTIME_NAME
from scripts.pilot_telemetry import PilotTelemetry

APP_NAME = RUNTIME_NAME


def prepare_config(resources: Path, runtime: Path) -> Path:
    launcher.ensure_runtime_directories(runtime)
    existing = runtime / "config/system.json"
    backup = runtime / "backups" / RELEASE / "system-before-upgrade.json"
    if existing.is_file() and not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(existing, backup)
    path = launcher.copy_default_config_if_missing(resources, runtime)
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    model = Path(payload.get("ai_vision_model_path") or "assets/models/yolov8n.onnx")
    if not model.is_absolute():
        model = resources / model
    # Repair a moved bundled installation, while preserving an existing custom model.
    if not model.is_file() and model.name == "yolov8n.onnx":
        model = resources / "assets/models/yolov8n.onnx"
    payload["ai_vision_model_path"] = str(model.resolve())
    payload["ai_vision_trigger_mode"] = "always"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def run_model_check(config: Path, resources: Path, runtime: Path) -> dict:
    output = runtime / "logs/video-only/model-check.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = check_model(config, output, resource_root=resources)
    except Exception as exc:
        report = {"passed": False, "scope": "model_smoke_only_not_field_accuracy",
                  "error_type": type(exc).__name__, "error": str(exc)}
    report.update(release=RELEASE, checked_at=datetime.now().isoformat(timespec="seconds"),
                  platform=platform.system(), platform_release=platform.release(),
                  logical_cpus=os.cpu_count())
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[{'OK' if report['passed'] else 'FAIL'}] Model self-check: {output}", flush=True)
    return report


def export_results(runtime: Path) -> Path:
    # Only a strict whitelist: never include operator tokens, RTSP URLs, DB or raw logs.
    destination = runtime / "feedback"
    destination.mkdir(exist_ok=True)
    output = destination / f"video-pilot-feedback-{datetime.now():%Y%m%d-%H%M%S}.zip"
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("model-check.json", "runtime-status.json", "monitor-telemetry.jsonl", "monitor-telemetry.previous.jsonl", 'service-events.jsonl', 'service-events.previous.jsonl', 'office-self-check.json'):
            source = runtime / "logs/video-only" / name
            if source.is_file():
                archive.write(source, name)
        archive.writestr("README.txt", "This archive contains model/startup diagnostics and bounded numeric/enum-only monitor telemetry.\n"
                         "Attach the completed field test record and approved, redacted video separately.\n")
    print(f"[OK] Feedback archive: {output}", flush=True)
    if os.name == "nt" and not os.environ.get("VIDEO_PILOT_NO_FOLDER_OPEN"):
        os.startfile(str(destination))
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="Pure video field pilot (separate from legacy app)")
    parser.add_argument("--runtime-dir", type=Path)
    parser.add_argument("--model-check", action="store_true")
    parser.add_argument("--collect-results", action="store_true")
    parser.add_argument('--door-scenario-check', action='store_true')
    parser.add_argument('--office-self-check', action='store_true')
    parser.add_argument('--replay-smoking', type=Path, metavar='VIDEO')
    parser.add_argument('--replay-output', type=Path)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument('--service-worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    resources = launcher.get_resource_root()
    env_data_dir = str(os.environ.get("ELEVATOR_MONITOR_DATA_DIR") or "").strip()
    runtime = (
        args.runtime_dir
        or (Path(env_data_dir).expanduser() if env_data_dir else Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME)
    ).resolve()
    if args.office_self_check:
        from scripts.office_self_check import run
        result = run(resources, runtime)
        print(json.dumps(result, ensure_ascii=True), flush=True)
        return 0 if result['passed'] else 1
    if args.replay_smoking:
        from scripts.replay_smoking import replay
        if args.replay_output is None:
            parser.error('--replay-smoking requires --replay-output (new JSONL file)')
        result = replay(args.replay_smoking, args.replay_output,
            resources/'assets/models/yolov8n.onnx', resources/'assets/models/smoking/smoking.onnx')
        print(json.dumps(result, ensure_ascii=True), flush=True)
        return 0
    if args.door_scenario_check:
        from scripts.door_scenario_check import run
        output = runtime / 'logs/video-only/door-scenario-check.json'
        result = run(output)
        print(f"[{'OK' if result['passed'] else 'FAIL'}] Isolated door logic check: {output}", flush=True)
        return 0 if result['passed'] else 1
    config = prepare_config(resources, runtime)
    if args.collect_results:
        export_results(runtime)
        return 0
    if not args.service_worker and not args.model_check:
        from scripts.pilot_supervisor import run_supervised
        port = launcher.pick_available_port(args.port)
        if getattr(sys, 'frozen', False):
            command = [sys.executable]
        else:
            # Windows venv python.exe is a redirector that creates another PID.
            # Use the real interpreter and preserve this source environment's
            # imports so the supervisor owns the actual service process.
            code = f"import sys,runpy;sys.path[:0]={sys.path!r};runpy.run_path({str(Path(__file__).resolve())!r},run_name='__main__')"
            command = [getattr(sys, '_base_executable', sys.executable), '-c', code]
        command += ['--service-worker', '--runtime-dir', str(runtime), '--port', str(port), '--no-browser']
        return run_supervised(command, runtime, port, RELEASE, no_browser=args.no_browser)
    payload = json.loads(config.read_text(encoding="utf-8"))
    if not payload.get("ai_vision_enabled"):
        print("[FAIL] Pure video pilot requires AI vision enabled. Enable it in the runtime configuration.")
        return 1
    report = run_model_check(config, resources, runtime)
    if args.model_check:
        return 0 if report["passed"] else 1
    if not report["passed"]:
        print("[FAIL] Model check failed. Monitoring has NOT started; see the report above.", flush=True)
        if sys.stdin.isatty():
            input("Press Enter to close...")
        return 1
    port = launcher.pick_available_port(args.port)
    os.environ.update(launcher.build_runtime_environment(resources, runtime, port))
    os.environ["ELEVATOR_MONITOR_RELEASE"] = RELEASE
    os.chdir(runtime)
    server_thread, errors = launcher.start_server_thread(lambda: launcher._run_server("127.0.0.1", port))
    url = f"http://127.0.0.1:{port}"
    if not launcher.wait_for_health(url + "/health", timeout_seconds=45):
        print(f"[FAIL] Service startup failed. Runtime: {runtime}", flush=True)
        return 1
    from scripts.pilot_websocket_check import check_websockets
    try:
        socket_report = check_websockets(url)
    except Exception as exc:
        print(f"[FAIL] Real WebSocket handshake/ping check failed: {type(exc).__name__}", flush=True)
        return 1
    status = {"release": RELEASE, "started_at": datetime.now().isoformat(timespec="seconds"),
              "model_smoke_passed": True, "service_healthy_at_start": True,
              "websocket_check": socket_report,
              "port": port, "scope": "startup_only_not_continuous_health"}
    (runtime / "logs/video-only/runtime-status.json").write_text(
        json.dumps(status, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] FIELD PILOT {RELEASE}: {url}", flush=True)
    print(f"[INFO] Runtime: {runtime}\n[INFO] Operator token: {config} (operator_token)", flush=True)
    print("[INFO] Keep this console open. Ctrl+C stops the application.", flush=True)
    if not args.no_browser:
        launcher.open_browser(url)
    def get_monitors():
        from backend.main import elevator_service
        return elevator_service._monitors if elevator_service else {}
    telemetry = PilotTelemetry(runtime, get_monitors)
    telemetry.start()
    try:
        while server_thread.is_alive():
            server_thread.join(timeout=.5)
        print('[FAIL] Service thread stopped; returning recovery control to the parent.', flush=True)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        telemetry.close()


if __name__ == "__main__":
    raise SystemExit(main())
