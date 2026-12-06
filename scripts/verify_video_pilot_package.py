"""Exercise a frozen pilot in an isolated writable runtime, with no Python on PATH."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.request import ProxyHandler, Request, build_opener
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.pilot_websocket_check import check_websockets
from scripts.video_pilot_release import RELEASE


def frontend_manifest(directory: Path) -> dict:
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file()}


def verify(app: Path, runtime: Path, output: Path, port: int, soak_seconds: int = 0, office_features: bool = False) -> dict:
    app, runtime, output = app.resolve(), runtime.resolve(), output.resolve()
    expected_frontend = frontend_manifest(Path(__file__).resolve().parents[1] / 'frontend/dist')
    packaged_frontend = frontend_manifest(app.parent / '_internal/frontend/dist')
    assert expected_frontend and all(packaged_frontend.get(name) == digest
                                     for name, digest in expected_frontend.items()), 'Stale packaged frontend'
    identity = json.loads((app.parent/'BUILD-IDENTITY.json').read_text(encoding='utf-8'))
    assert identity['release'] == RELEASE and Path(identity['source_root']).resolve() == Path(__file__).resolve().parents[1]
    assert all(hashlib.sha256((Path(__file__).resolve().parents[1]/name).read_bytes()).hexdigest() == digest
               for name,digest in identity['source_sha256'].items()), 'Source project mismatch'
    runtime.mkdir(parents=True, exist_ok=True)
    old_status = runtime / "logs/video-only/runtime-status.json"
    old_status.unlink(missing_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PYTHON", "ELEVATOR_MONITOR_", "VIRTUAL_ENV"))}
    env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
    env["VIDEO_PILOT_NO_FOLDER_OPEN"] = "1"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    office_self_check = None
    if office_features:
        checked = subprocess.run([str(app), '--office-self-check', '--runtime-dir', str(runtime)],
            cwd=runtime, env=env, capture_output=True, timeout=90, creationflags=flags)
        (output.parent/(output.stem+'-office-self-check.log')).write_bytes(checked.stdout+checked.stderr)
        assert checked.returncode == 0, 'Frozen process/TTS preparation check failed'
        office_self_check = json.loads((runtime/'logs/video-only/office-self-check.json').read_text(encoding='utf-8'))
        assert office_self_check['passed']
    check = subprocess.run([str(app), "--model-check", "--runtime-dir", str(runtime)],
                           cwd=runtime, env=env, capture_output=True, timeout=90, creationflags=flags)
    (output.parent / (output.stem + "-model.log")).write_bytes(check.stdout + check.stderr)
    assert check.returncode == 0, f"Frozen model check failed: {check.returncode}"
    model_report = json.loads((runtime / "logs/video-only/model-check.json").read_text(encoding="utf-8"))
    assert model_report["passed"]
    scenario = subprocess.run([str(app), '--door-scenario-check', '--runtime-dir', str(runtime)],
                              cwd=runtime, env=env, capture_output=True, timeout=30, creationflags=flags)
    assert scenario.returncode == 0
    scenario_report = json.loads((runtime / 'logs/video-only/door-scenario-check.json').read_text(encoding='utf-8'))
    assert scenario_report['passed'] and not scenario_report['live_alarm_created']
    log = output.parent / (output.stem + "-server.log")
    opener = build_opener(ProxyHandler({}))
    with log.open("wb") as stream:
        process = subprocess.Popen([str(app), "--runtime-dir", str(runtime), "--no-browser", "--port", str(port)],
                                   cwd=runtime, env=env, stdout=stream, stderr=stream, creationflags=flags)
        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Packaged service exited: {process.returncode}; see {log}")
                try:
                    status = json.loads((runtime / "logs/video-only/runtime-status.json").read_text(encoding="utf-8"))
                    if status.get("service_healthy_at_start"):
                        break
                except (OSError, ValueError):
                    pass
                time.sleep(0.5)
            else:
                raise TimeoutError("Packaged service did not start")
            base = f"http://127.0.0.1:{status['port']}"
            def get(route):
                with opener.open(base + route, timeout=15) as response:
                    return response.status, response.read()
            assert json.loads(get("/health")[1])["release"] == RELEASE
            # Startup must deserialize every persisted device and calibration.
            assert get('/api/elevators')[0] == 200
            websocket_check = check_websockets(base)
            assert status["websocket_check"]["alarm_upgrade"] == 101
            code, html = get("/")
            assert code == 200 and b"<html" in html.lower()
            asset = re.search(rb'(?:src|href)="(/assets/[^" ]+)"', html)
            assert asset and get(asset[1].decode())[0] == 200
            settings = json.loads(get("/api/config")[1])
            assert settings["ai_vision_enabled"] and settings["ai_vision_input_size"] == 640
            assert settings["ai_vision_trigger_mode"] == "always"
            assert not settings["enable_voice"] and not settings["enable_push"]
            assert settings["auth_enabled"]
            preflight = json.loads(get("/api/config/ai-vision/preflight")[1])
            config = json.loads((runtime / "config/system.json").read_text(encoding="utf-8"))
            login = Request(base + "/api/auth/login", method="POST",
                            headers={"Content-Type": "application/json"},
                            data=json.dumps({"operator_token": config["operator_token"]}).encode())
            with opener.open(login, timeout=15) as response:
                assert json.load(response)["write_access"]
            office_api = None
            if office_features:
                from scripts.office_api_check import check as check_office
                office_api = check_office(base, opener, config['operator_token'])
            assert Path(settings["ai_vision_model_path"]).is_file()
            latencies = []
            if soak_seconds:
                from websockets.sync.client import connect
                with connect(base.replace("http://", "ws://") + "/ws/alarms", proxy=None) as socket:
                    deadline = time.monotonic() + soak_seconds
                    while time.monotonic() < deadline:
                        start = time.perf_counter()
                        assert get("/health")[0] == 200
                        socket.send("ping")
                        assert socket.recv(timeout=3) == "pong"
                        latencies.append(round((time.perf_counter() - start) * 1000, 2))
                        time.sleep(1)
        finally:
            process.terminate()
            process.wait(timeout=20)
    exported = subprocess.run([str(app), "--runtime-dir", str(runtime), "--collect-results"],
                              cwd=runtime, env=env, capture_output=True, timeout=30, creationflags=flags)
    assert exported.returncode == 0
    import zipfile
    feedback = max((runtime / "feedback").glob("*.zip"))
    with zipfile.ZipFile(feedback) as archive:
        assert {"model-check.json", "runtime-status.json", "README.txt"}.issubset(archive.namelist())
        assert set(archive.namelist()) <= {"model-check.json", "runtime-status.json", "README.txt", "monitor-telemetry.jsonl", "monitor-telemetry.previous.jsonl", 'service-events.jsonl', 'service-events.previous.jsonl', 'office-self-check.json'}
        assert all(config["operator_token"].encode() not in archive.read(name) for name in archive.namelist())
    report = {"passed": True, "release": RELEASE, "scope": "packaged_model_and_local_service_not_field_accuracy",
              "websocket_check": websocket_check,
              "local_service_soak": {"requested_seconds": soak_seconds, "samples": len(latencies),
                  "max_http_and_ws_roundtrip_ms": max(latencies) if latencies else None,
                  "camera_connected": False},
              "checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
              "app_sha256": hashlib.sha256(app.read_bytes()).hexdigest(),
              "frontend_files_sha256": expected_frontend,
              'frozen_door_scenarios_passed': True,
              'source_project_verified': True,
              "python_removed_from_PATH": True, "model_sha256": model_report["model_sha256"],
              "model_scenes": [{k: s[k] for k in ("scene", "passed", "confirmed_person_count", "inference_ms")}
                               for s in model_report["scenes"]],
              "checks": ["frozen_model_inference", "unicode_space_paths", "http_health", "frontend_html_and_asset",
                         "model_enabled_640_always", "notifications_disabled", "unique_token_login",
                         "feedback_export_without_token", "real_websocket_101_and_ping_pong"], "model_preflight": preflight}
    if office_features:
        report.update(office_self_check=office_self_check, office_api=office_api)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--port", type=int, default=18618)
    parser.add_argument("--soak-seconds", type=int, default=0)
    parser.add_argument('--office-features', action='store_true')
    args = parser.parse_args()
    result = verify(args.app, args.runtime, args.output, args.port, args.soak_seconds, args.office_features)
    print(json.dumps(result, ensure_ascii=True, indent=2))
