import shutil
from pathlib import Path
import sys
import uuid

import cv2
from fastapi.testclient import TestClient
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.api import elevators  # noqa: E402
import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.assignees import set_assignee_db  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402


def test_snapshot_and_calibrate_routes_exist():
    paths = {route.path for route in elevators.router.routes}
    assert "/api/elevators/{elevator_id}/snapshot" in paths
    assert "/api/elevators/{elevator_id}/preview.mjpg" in paths
    assert "/api/elevators/{elevator_id}/live.mjpg" in paths
    assert "/api/elevators/{elevator_id}/calibrate" in paths


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_runtime(db_service, alarm_service, elevator_service, system_config):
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
    set_assignee_db(db_service)
    return previous, TestClient(main_module.app)


def restore_runtime(previous):
    main_module.db_service = previous["db_service"]
    main_module.alarm_service = previous["alarm_service"]
    main_module.voice_service = previous["voice_service"]
    main_module.elevator_service = previous["elevator_service"]
    main_module.system_config = previous["system_config"]
    set_alarm_service(previous["alarm_service"])
    set_elevator_service(previous["elevator_service"])
    set_config(previous["system_config"])
    set_assignee_db(previous["db_service"])


def test_elevator_api_round_trips_camera_vendor_and_model():
    temp_dir = make_test_dir("elevator-camera-metadata")
    db_path = temp_dir / "elevator-camera-metadata.db"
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

    previous, client = install_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        create_response = client.post(
            "/api/elevators",
            json={
                "name": "Ezviz Metadata Elevator",
                "rtsp_url": "rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
                "location": "North Lobby",
                "camera_ip": "192.168.1.24",
                "camera_port": 554,
                "camera_vendor": "ezviz",
                "camera_model": "CS-H4-V201-1H3WKFL",
                "has_audio": True,
            },
            headers={"X-Operator-Token": "secret-token"},
        )
        assert create_response.status_code == 200
        payload = create_response.json()
        assert payload["camera_vendor"] == "ezviz"
        assert payload["camera_model"] == "CS-H4-V201-1H3WKFL"
        assert payload["camera_ip"] == "192.168.1.24"
        assert payload["camera_port"] == 554

        fetch_response = client.get(f"/api/elevators/{payload['id']}")
        assert fetch_response.status_code == 200
        fetched = fetch_response.json()
        assert fetched["camera_vendor"] == "ezviz"
        assert fetched["camera_model"] == "CS-H4-V201-1H3WKFL"
        assert fetched["camera_ip"] == "192.168.1.24"
        assert fetched["camera_port"] == 554
    finally:
        restore_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_api_accepts_assignee_binding_on_create():
    temp_dir = make_test_dir("elevator-create-assignee")
    db_path = temp_dir / "elevator-create-assignee.db"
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

    previous, client = install_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        assignee_response = client.post(
            "/api/assignees",
            json={
                "name": "Onboarding Assignee",
                "phone": "13900003333",
                "wechat_openid": "openid-onboarding",
            },
            headers={"X-Operator-Token": "secret-token"},
        )
        assert assignee_response.status_code == 200
        assignee = assignee_response.json()

        create_response = client.post(
            "/api/elevators",
            json={
                "name": "Onboarding Elevator",
                "rtsp_url": "rtsp://admin:pass@192.168.1.30:554/Streaming/Channels/101",
                "location": "West Lobby",
                "assignee_id": assignee["id"],
            },
            headers={"X-Operator-Token": "secret-token"},
        )
        assert create_response.status_code == 200
        payload = create_response.json()
        assert payload["assignee_id"] == assignee["id"]

        fetch_response = client.get(f"/api/elevators/{payload['id']}")
        assert fetch_response.status_code == 200
        assert fetch_response.json()["assignee_id"] == assignee["id"]
    finally:
        restore_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_snapshot_endpoint_can_return_stale_cached_frame_when_requested():
    temp_dir = make_test_dir("elevator-snapshot-stale")
    db_path = temp_dir / "elevator-snapshot-stale.db"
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

    previous, client = install_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        elevator = elevator_service.create_elevator(
            name="Stale Snapshot Elevator",
            rtsp_url="rtsp://127.0.0.1:8554/stale-snapshot",
            location="Field Lobby",
        )

        class FakeMonitor:
            def __init__(self):
                self.include_stale_calls = []
                self.frame = np.full((24, 24, 3), fill_value=128, dtype=np.uint8)

            def is_running(self):
                return True

            def get_latest_frame(self, include_stale=False):
                self.include_stale_calls.append(include_stale)
                return self.frame if include_stale else None

            def get_diagnostics(self):
                return {
                    "elevator_id": elevator.id,
                    "elevator_name": elevator.name,
                    "is_running": True,
                    "is_connected": False,
                    "latest_frame_available": False,
                    "last_frame_at": "2026-05-18T10:00:00",
                    "last_frame_age_seconds": 18.5,
                    "last_error": "frame_stale",
                    "read_failures": 0,
                    "fps": 0,
                    "stream_state": "stale",
                    "first_frame_received": True,
                    "reconnect_attempts": 1,
                    "frozen_frame_suspected": False,
                    "frame_repeat_count": 0,
                    "frame_repeat_seconds": 0.0,
                    "effective_online": False,
                    "roi_health": {"status": "valid"},
                }

        fake_monitor = FakeMonitor()
        elevator_service._monitors[elevator.id] = fake_monitor

        failed_response = client.get(f"/api/elevators/{elevator.id}/snapshot")
        assert failed_response.status_code == 404

        stale_response = client.get(f"/api/elevators/{elevator.id}/snapshot?include_stale=true")

        assert stale_response.status_code == 200
        assert stale_response.headers["content-type"].startswith("image/jpeg")
        assert stale_response.headers["x-frame-stale"] == "true"
        assert stale_response.headers["x-last-frame-age-seconds"] == "18.5"
        decoded = cv2.imdecode(np.frombuffer(stale_response.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert decoded is not None
        assert fake_monitor.include_stale_calls == [False, True]
    finally:
        restore_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)
