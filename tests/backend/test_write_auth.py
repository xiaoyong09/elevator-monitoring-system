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
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_write_routes_require_operator_token_when_auth_enabled():
    temp_dir = make_test_dir("write-auth")
    db_path = temp_dir / "auth.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = None
    main_module.elevator_service = elevator_service
    main_module.system_config = system_config

    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_config(system_config)

    client = TestClient(main_module.app)

    try:
        read_response = client.get("/api/elevators")
        assert read_response.status_code == 200

        write_response = client.post(
            "/api/elevators",
            json={
                "name": "Secured Elevator",
                "rtsp_url": "rtsp://127.0.0.1:8554/secured",
            },
        )
        assert write_response.status_code == 401

        allowed_response = client.post(
            "/api/elevators",
            json={
                "name": "Secured Elevator",
                "rtsp_url": "rtsp://127.0.0.1:8554/secured",
            },
            headers={"X-Operator-Token": "secret-token"},
        )
        assert allowed_response.status_code == 200
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_config(previous["system_config"])
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_requires_operator_token_when_auth_enabled():
    temp_dir = make_test_dir("voice-write-auth")
    db_path = temp_dir / "voice-auth.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = None
    main_module.elevator_service = elevator_service
    main_module.system_config = system_config

    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_config(system_config)

    client = TestClient(main_module.app)

    try:
        write_response = client.post("/api/config/voice/test", json={})
        assert write_response.status_code == 401

        allowed_response = client.post(
            "/api/config/voice/test",
            json={},
            headers={"X-Operator-Token": "secret-token"},
        )
        assert allowed_response.status_code == 200
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_config(previous["system_config"])
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_auth_status_reports_open_write_when_disabled():
    temp_dir = make_test_dir("auth-status-open")
    db_path = temp_dir / "auth-open.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=False,
    )

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = None
    main_module.elevator_service = elevator_service
    main_module.system_config = system_config

    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_config(system_config)

    client = TestClient(main_module.app)

    try:
        response = client.get("/api/auth/status")

        assert response.status_code == 200
        payload = response.json()
        assert payload["auth_enabled"] is False
        assert payload["authenticated"] is True
        assert payload["write_access"] is True
        assert payload["mode"] == "open_write"
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_config(previous["system_config"])
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_auth_status_and_login_validate_shared_token_when_enabled():
    temp_dir = make_test_dir("auth-login")
    db_path = temp_dir / "auth-login.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = None
    main_module.elevator_service = elevator_service
    main_module.system_config = system_config

    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_config(system_config)

    client = TestClient(main_module.app)

    try:
        status_response = client.get("/api/auth/status")
        assert status_response.status_code == 200
        status_payload = status_response.json()
        assert status_payload["auth_enabled"] is True
        assert status_payload["authenticated"] is False
        assert status_payload["write_access"] is False
        assert status_payload["mode"] == "read_only"

        failed_login = client.post("/api/auth/login", json={"operator_token": "wrong-token"})
        assert failed_login.status_code == 401

        success_login = client.post("/api/auth/login", json={"operator_token": "secret-token"})
        assert success_login.status_code == 200
        success_payload = success_login.json()
        assert success_payload["auth_enabled"] is True
        assert success_payload["authenticated"] is True
        assert success_payload["write_access"] is True
        assert success_payload["mode"] == "authenticated"

        header_status = client.get("/api/auth/status", headers={"X-Operator-Token": "secret-token"})
        assert header_status.status_code == 200
        assert header_status.json()["authenticated"] is True

        logout_response = client.post("/api/auth/logout")
        assert logout_response.status_code == 200
        assert logout_response.json()["logged_out"] is True
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_config(previous["system_config"])
        shutil.rmtree(temp_dir, ignore_errors=True)
