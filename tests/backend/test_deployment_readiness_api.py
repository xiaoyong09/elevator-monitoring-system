import shutil
import sys
import uuid
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_fallback_runtime  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402
from backend.services.voice_service import VoiceService  # noqa: E402


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_test_runtime(db_service, alarm_service, elevator_service, system_config, voice_service=None):
    app_state = main_module.app.state
    had_app_runtime = hasattr(app_state, "runtime")
    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
        "frontend_dist": main_module.FRONTEND_DIST,
        "app_runtime": getattr(app_state, "runtime", None),
        "had_app_runtime": had_app_runtime,
        "fallback_runtime": get_fallback_runtime(),
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = voice_service
    main_module.elevator_service = elevator_service
    main_module.system_config = system_config

    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_config(system_config)
    runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        voice_service=voice_service,
        elevator_service=elevator_service,
        frontend_dist=None,
    )
    bind_runtime(main_module.app, runtime)
    bind_fallback_runtime(runtime)

    return previous, TestClient(main_module.app)


def restore_test_runtime(previous):
    main_module.db_service = previous["db_service"]
    main_module.alarm_service = previous["alarm_service"]
    main_module.voice_service = previous["voice_service"]
    main_module.elevator_service = previous["elevator_service"]
    main_module.system_config = previous["system_config"]
    main_module.FRONTEND_DIST = previous["frontend_dist"]
    set_alarm_service(previous["alarm_service"])
    set_elevator_service(previous["elevator_service"])
    set_config(previous["system_config"])
    if previous["had_app_runtime"]:
        bind_runtime(main_module.app, previous["app_runtime"])
    elif hasattr(main_module.app.state, "runtime"):
        delattr(main_module.app.state, "runtime")
    bind_fallback_runtime(previous["fallback_runtime"])


def test_deployment_readiness_reports_blocking_frontend_and_operator_token():
    temp_dir = make_test_dir("deployment-readiness-blocking")
    db_path = temp_dir / "blocking.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="",
        enable_voice=False,
        tts_enabled=False,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = temp_dir / "missing-frontend-dist"

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        assert payload["overall_status"] == "fail"
        assert payload["blocking_count"] >= 2

        checks = {item["key"]: item for item in payload["checks"]}
        assert checks["frontend_build"]["status"] == "fail"
        assert checks["write_access"]["status"] == "fail"
        assert "index.html" in checks["frontend_build"]["summary"]
        assert "operator token" in checks["write_access"]["summary"].lower()
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_treats_blank_operator_token_as_missing():
    temp_dir = make_test_dir("deployment-readiness-blank-token")
    db_path = temp_dir / "blank-token.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")
    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="   ",
        enable_voice=False,
        tts_enabled=False,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        checks = {item["key"]: item for item in response.json()["checks"]}
        assert checks["write_access"]["status"] == "fail"
        assert "operator token is missing" in checks["write_access"]["summary"].lower()
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_summarizes_existing_elevator_risks():
    temp_dir = make_test_dir("deployment-readiness-elevators")
    db_path = temp_dir / "elevators.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Missing RTSP Elevator",
        rtsp_url="",
        location="Lobby A",
        camera_ip="192.168.1.20",
        has_audio=False,
    )
    elevator_service.create_elevator(
        name="Unknown Vendor Elevator",
        rtsp_url="rtsp://192.168.1.21/live",
        location="Lobby B",
        camera_ip="192.168.1.21",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=False,
        enable_voice=True,
        tts_enabled=True,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        assert payload["overall_status"] == "fail"
        assert payload["blocking_count"] >= 2
        assert payload["warning_count"] >= 1
        assert payload["elevator_summary"]["total"] == 2
        assert payload["elevator_summary"]["missing_rtsp_count"] == 1
        assert payload["elevator_summary"]["missing_assignee_count"] == 2
        assert payload["elevator_summary"]["missing_calibration_count"] == 2
        assert payload["elevator_summary"]["vendor_unknown_count"] == 1
        release_card = payload["release_blocker_card"]
        release_items = {item["key"]: item for item in release_card["items"]}
        assert release_card["ready"] is False
        assert release_card["status"] == "blocked"
        assert release_card["issue_count"] == 3
        assert release_card["blocking_count"] == 5
        assert release_items["missing_assignee"]["count"] == 2
        assert release_items["missing_assignee"]["action"]["route"] == "/elevators"
        assert release_items["missing_calibration"]["count"] == 2
        assert release_items["missing_calibration"]["action"]["route"].endswith("/config")
        assert release_items["vendor_unknown"]["count"] == 1
        assert release_items["vendor_unknown"]["affected_elevators"][0]["camera_vendor_label"] == "未识别"

        checks = {item["key"]: item for item in payload["checks"]}
        assert checks["write_access"]["status"] == "fail"
        assert checks["elevator_inventory"]["status"] == "fail"
        assert set(checks["elevator_inventory"]["details"]["blocking_fields"]) == {
            "missing_assignee_count",
            "missing_calibration_count",
            "vendor_unknown_count",
        }
        assert checks["voice_runtime"]["status"] == "warn"
        assert checks["voice_delivery"]["status"] == "warn"
        assert checks["voice_delivery"]["details"]["vendor_unknown_count"] == 1
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_blocks_unprotected_writes_and_field_inventory_gaps():
    temp_dir = make_test_dir("deployment-readiness-release-gates")
    db_path = temp_dir / "release-gates.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Unassigned Uncalibrated Elevator",
        rtsp_url="rtsp://192.168.1.31/live",
        location="Lobby E",
        camera_ip="192.168.1.31",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=False,
        enable_voice=False,
        tts_enabled=False,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        checks = {item["key"]: item for item in payload["checks"]}

        assert payload["overall_status"] == "fail"
        assert payload["blocking_count"] >= 2
        assert checks["write_access"]["status"] == "fail"
        assert checks["elevator_inventory"]["status"] == "fail"
        assert checks["elevator_inventory"]["details"]["missing_assignee_count"] == 1
        assert checks["elevator_inventory"]["details"]["missing_calibration_count"] == 1
        assert checks["elevator_inventory"]["details"]["vendor_unknown_count"] == 1
        assert "field release is blocked" in checks["elevator_inventory"]["summary"].lower()
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_warns_about_unknown_camera_vendors_even_when_voice_is_disabled():
    temp_dir = make_test_dir("deployment-readiness-voice-disabled-vendor")
    db_path = temp_dir / "voice-disabled-vendor.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Unknown Vendor With Voice Off",
        rtsp_url="rtsp://192.168.1.32/live",
        location="Lobby F",
        camera_ip="192.168.1.32",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="secret-token",
        enable_voice=False,
        tts_enabled=False,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        checks = {item["key"]: item for item in payload["checks"]}

        assert checks["voice_delivery"]["status"] == "warn"
        assert checks["voice_delivery"]["details"]["vendor_unknown_count"] == 1
        assert "unknown camera vendor" in checks["voice_delivery"]["summary"].lower()
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_warns_unknown_camera_even_when_voice_disabled():
    temp_dir = make_test_dir("deployment-readiness-disabled-voice-unknown")
    db_path = temp_dir / "disabled-voice-unknown.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Unknown Vendor Elevator",
        rtsp_url="rtsp://192.168.88.10/live",
        location="Lobby B",
        camera_ip="192.168.88.10",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=False,
        enable_voice=False,
        tts_enabled=False,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        checks = {item["key"]: item for item in payload["checks"]}

        assert checks["voice_delivery"]["status"] == "warn"
        assert checks["voice_delivery"]["details"]["vendor_unknown_count"] == 1
        assert "unknown camera vendor" in checks["voice_delivery"]["summary"].lower()
        assert any("camera-side playback" in action for action in checks["voice_delivery"]["suggested_actions"])
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_warns_about_optional_online_dependencies_for_offline_sites():
    temp_dir = make_test_dir("deployment-readiness-offline-risks")
    db_path = temp_dir / "offline-risks.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Cloud Stream Elevator",
        rtsp_url="ezopen://open.ys7.com/ABCDEF123456/1.live",
        location="Lobby Cloud",
        camera_ip="open.ys7.com",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="secret-token",
        enable_voice=True,
        tts_enabled=True,
        tts_provider="custom_http",
        custom_tts_endpoint="https://tts.example.test/render",
        custom_tts_api_key="tts-secret",
        custom_tts_voice_id="voice-007",
        push_enabled=True,
        push_webhook="https://push.example.test/hook",
        wechat_enabled=True,
        wechat_app_id="app-id",
        wechat_app_secret="secret",
        wechat_template_id_trap="trap-template",
        wechat_template_id_door_block="door-template",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        checks = {item["key"]: item for item in payload["checks"]}
        offline_check = checks["offline_external_dependencies"]

        assert offline_check["status"] == "warn"
        assert offline_check["details"]["custom_http_tts_enabled"] is True
        assert offline_check["details"]["wechat_enabled"] is True
        assert offline_check["details"]["push_webhook_enabled"] is True
        assert offline_check["details"]["cloud_or_external_stream_count"] == 1
        assert set(offline_check["details"]["risk_keys"]) == {
            "custom_http_tts_enabled",
            "wechat_enabled",
            "push_webhook_enabled",
            "cloud_or_external_stream_count",
        }
        assert any("direct LAN rtsp" in action for action in offline_check["suggested_actions"])
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_reports_known_vendor_talkback_gap():
    temp_dir = make_test_dir("deployment-readiness-voice-route")
    db_path = temp_dir / "voice-route.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Hikvision Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.22:554/Streaming/Channels/101",
        location="Lobby C",
        camera_ip="192.168.1.22",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=False,
        enable_voice=True,
        tts_enabled=True,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        checks = {item["key"]: item for item in payload["checks"]}

        assert checks["voice_delivery"]["status"] == "pass"
        assert checks["voice_delivery"]["details"]["evaluated_count"] == 1
        assert checks["voice_delivery"]["details"]["supported_count"] == 1
        assert checks["voice_delivery"]["details"]["adapter_missing_count"] == 0
        assert "ready" in checks["voice_delivery"]["summary"].lower()
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_deployment_readiness_counts_dahua_nvr_requirement_as_voice_risk():
    temp_dir = make_test_dir("deployment-readiness-dahua-nvr")
    db_path = temp_dir / "voice-route.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator_service.create_elevator(
        name="Dahua Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.24:554/cam/realmonitor?channel=1&subtype=0",
        location="Lobby D",
        camera_ip="192.168.1.24",
        has_audio=True,
    )
    frontend_dist = temp_dir / "frontend-dist"
    frontend_dist.mkdir(parents=True, exist_ok=True)
    (frontend_dist / "index.html").write_text("<html></html>", encoding="utf-8")

    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=False,
        enable_voice=True,
        tts_enabled=True,
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
        voice_service=VoiceService(enabled=False),
    )
    main_module.FRONTEND_DIST = frontend_dist

    try:
        response = client.get("/api/system/deployment-readiness")

        assert response.status_code == 200
        payload = response.json()
        checks = {item["key"]: item for item in payload["checks"]}

        assert checks["voice_delivery"]["status"] == "warn"
        assert checks["voice_delivery"]["details"]["evaluated_count"] == 1
        assert checks["voice_delivery"]["details"]["nvr_required_count"] == 1
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)
