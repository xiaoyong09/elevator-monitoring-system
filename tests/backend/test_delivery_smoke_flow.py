import json
import shutil
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
import pytest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.alarm import AlarmStatus, create_door_block_alarm, create_trap_alarm  # noqa: E402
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


@pytest.fixture
def isolated_client(monkeypatch):
    temp_dir = make_test_dir("delivery-smoke")
    db_path = temp_dir / "elevator.db"
    config_path = temp_dir / "system.json"

    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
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
    monkeypatch.setattr("backend.api.config.CONFIG_PATH", config_path)

    client = TestClient(main_module.app)

    try:
        yield client, db_service, elevator_service, config_path
    finally:
        alarm_service.stop()
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_config(previous["system_config"])
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_crud_round_trip(isolated_client):
    client, _, _, _ = isolated_client

    list_response = client.get("/api/elevators")
    assert list_response.status_code == 200
    assert list_response.json() == []

    create_response = client.post(
        "/api/elevators",
        json={
            "name": "Test Elevator A",
            "rtsp_url": "rtsp://127.0.0.1:8554/test-a",
            "location": "Lobby",
            "building": "Tower A",
            "floor": "1F",
            "camera_ip": "127.0.0.1",
            "camera_port": 554,
            "has_audio": True,
            "config": {
                "suspect_threshold": 240,
                "tip_notification_time": 90,
                "door_block_time": 75,
                "door_stable_time": 4,
                "door_variance_threshold": 650,
                "flow_threshold": 0.5,
                "consecutive_frames": 6,
            },
        },
    )
    assert create_response.status_code == 200
    created = create_response.json()
    assert created["name"] == "Test Elevator A"
    assert created["config"]["suspect_threshold"] == 240

    elevator_id = created["id"]

    update_response = client.put(
        f"/api/elevators/{elevator_id}",
        json={
            "location": "Lobby East",
            "config": {
                "suspect_threshold": 300,
                "tip_notification_time": 120,
                "door_block_time": 80,
                "door_stable_time": 5,
                "door_variance_threshold": 700,
                "flow_threshold": 0.6,
                "consecutive_frames": 7,
            },
            "rois": [
                {
                    "x": 10,
                    "y": 20,
                    "width": 30,
                    "height": 40,
                    "type": "door",
                    "name": "Door ROI",
                }
            ],
        },
    )
    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["location"] == "Lobby East"
    assert updated["config"]["flow_threshold"] == 0.6
    assert updated["rois"][0]["name"] == "Door ROI"

    get_response = client.get(f"/api/elevators/{elevator_id}")
    assert get_response.status_code == 200
    fetched = get_response.json()
    assert fetched["location"] == "Lobby East"
    assert fetched["rois"][0]["type"] == "door"

    list_after_create = client.get("/api/elevators")
    assert list_after_create.status_code == 200
    assert len(list_after_create.json()) == 1

    delete_response = client.delete(f"/api/elevators/{elevator_id}")
    assert delete_response.status_code == 200

    list_after_delete = client.get("/api/elevators")
    assert list_after_delete.status_code == 200
    assert list_after_delete.json() == []


def test_alarm_lifecycle_round_trip(isolated_client):
    client, db_service, elevator_service, _ = isolated_client

    elevator = elevator_service.create_elevator(
        name="Alarm Test Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm",
        location="Alarm Lobby",
    )
    alarm = create_trap_alarm(elevator)
    db_service.save_alarm(alarm)

    pending_response = client.get("/api/alarms/pending")
    assert pending_response.status_code == 200
    pending = pending_response.json()
    assert len(pending) == 1
    assert pending[0]["status"] == "pending"

    handle_response = client.post(
        f"/api/alarms/{alarm.id}/start-handle",
        json={"handler": "tester", "note": "accepted"},
    )
    assert handle_response.status_code == 200

    handling_response = client.get(f"/api/alarms/{alarm.id}")
    assert handling_response.status_code == 200
    assert handling_response.json()["status"] == "handling"
    assert handling_response.json()["handler"] == "tester"
    assert handling_response.json()["handle_note"] == "accepted"

    resolve_response = client.post(
        f"/api/alarms/{alarm.id}/resolve",
        json={"handler": "tester", "note": "resolved in smoke test"},
    )
    assert resolve_response.status_code == 200

    resolved_response = client.get(f"/api/alarms/{alarm.id}")
    assert resolved_response.status_code == 200
    resolved = resolved_response.json()
    assert resolved["status"] == "resolved"
    assert resolved["handler"] == "tester"


def test_alarm_trend_report_round_trip(isolated_client):
    client, db_service, elevator_service, _ = isolated_client

    elevator_a = elevator_service.create_elevator(
        name="Trend Elevator A",
        rtsp_url="rtsp://127.0.0.1:8554/trend-a",
        location="Trend Lobby A",
    )
    elevator_b = elevator_service.create_elevator(
        name="Trend Elevator B",
        rtsp_url="rtsp://127.0.0.1:8554/trend-b",
        location="Trend Lobby B",
    )

    now = datetime.now().replace(hour=9, minute=0, second=0, microsecond=0)

    pending_alarm = create_trap_alarm(elevator_a)
    pending_alarm.id = "trend-pending"
    pending_alarm.occurred_at = now - timedelta(days=2)
    pending_alarm.created_at = pending_alarm.occurred_at
    pending_alarm.updated_at = pending_alarm.occurred_at

    handling_alarm = create_door_block_alarm(elevator_a)
    handling_alarm.id = "trend-handling"
    handling_alarm.occurred_at = now - timedelta(days=1)
    handling_alarm.created_at = handling_alarm.occurred_at
    handling_alarm.updated_at = handling_alarm.occurred_at
    handling_alarm.status = AlarmStatus.HANDLING
    handling_alarm.handler = "operator-a"

    resolved_alarm = create_trap_alarm(elevator_b)
    resolved_alarm.id = "trend-resolved"
    resolved_alarm.occurred_at = now - timedelta(days=1)
    resolved_alarm.created_at = resolved_alarm.occurred_at
    resolved_alarm.updated_at = resolved_alarm.occurred_at + timedelta(minutes=20)
    resolved_alarm.status = AlarmStatus.RESOLVED
    resolved_alarm.resolved_at = resolved_alarm.updated_at
    resolved_alarm.duration_seconds = 1200
    resolved_alarm.handler = "operator-b"

    closed_alarm = create_door_block_alarm(elevator_b)
    closed_alarm.id = "trend-closed"
    closed_alarm.occurred_at = now
    closed_alarm.created_at = closed_alarm.occurred_at
    closed_alarm.updated_at = closed_alarm.occurred_at + timedelta(minutes=5)
    closed_alarm.status = AlarmStatus.CLOSED

    for alarm in [pending_alarm, handling_alarm, resolved_alarm, closed_alarm]:
        db_service.save_alarm(alarm)

    response = client.get("/api/alarms/trend", params={"days": 7})

    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"]["total"] == 4
    assert payload["summary"]["pending"] == 1
    assert payload["summary"]["resolved_or_closed"] == 2
    assert payload["by_type"]["trap"] == 2
    assert payload["by_type"]["door_block"] == 2
    assert payload["by_status"]["handling"] == 1
    assert payload["applied_filters"]["days"] == 7
    assert len(payload["series"]) == 7
    assert any(item["date"] == now.date().isoformat() and item["total"] == 1 for item in payload["series"])
    assert any(item["date"] == (now - timedelta(days=1)).date().isoformat() and item["total"] == 2 for item in payload["series"])
    assert payload["top_elevators"][0]["total"] >= 2

    filtered = client.get(
        "/api/alarms/trend",
        params={"days": 7, "alarm_type": "door_block", "status": "handling"},
    )

    assert filtered.status_code == 200
    filtered_payload = filtered.json()
    assert filtered_payload["summary"]["total"] == 1
    assert filtered_payload["by_type"]["door_block"] == 1
    assert filtered_payload["by_status"]["handling"] == 1
    assert all(item["total"] in {0, 1} for item in filtered_payload["series"])


def test_alarm_api_supports_explicit_date_range_filters(isolated_client):
    client, db_service, elevator_service, _ = isolated_client
    elevator = elevator_service.create_elevator(
        name="Alarm Date Range Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-date-range",
        location="Alarm Date Lobby",
    )

    older_alarm = create_trap_alarm(elevator)
    older_alarm.id = "alarm-date-older"
    older_alarm.occurred_at = datetime(2026, 5, 7, 9, 0, 0)
    older_alarm.created_at = older_alarm.occurred_at
    older_alarm.updated_at = older_alarm.occurred_at

    newer_alarm = create_door_block_alarm(elevator)
    newer_alarm.id = "alarm-date-newer"
    newer_alarm.occurred_at = datetime(2026, 5, 9, 18, 30, 0)
    newer_alarm.created_at = newer_alarm.occurred_at
    newer_alarm.updated_at = newer_alarm.occurred_at
    newer_alarm.status = AlarmStatus.HANDLING

    for alarm in [older_alarm, newer_alarm]:
        db_service.save_alarm(alarm)

    list_response = client.get(
        "/api/alarms",
        params={
            "start_date": "2026-05-09",
            "end_date": "2026-05-09",
        },
    )

    assert list_response.status_code == 200
    assert [item["id"] for item in list_response.json()] == ["alarm-date-newer"]

    trend_response = client.get(
        "/api/alarms/trend",
        params={
            "start_date": "2026-05-07",
            "end_date": "2026-05-09",
        },
    )

    assert trend_response.status_code == 200
    trend_payload = trend_response.json()
    assert trend_payload["applied_filters"]["start_date"] == "2026-05-07"
    assert trend_payload["applied_filters"]["end_date"] == "2026-05-09"
    assert trend_payload["summary"]["total"] == 2
    assert len(trend_payload["series"]) == 3
    assert any(item["date"] == "2026-05-07" and item["total"] == 1 for item in trend_payload["series"])
    assert any(item["date"] == "2026-05-09" and item["total"] == 1 for item in trend_payload["series"])


def test_system_config_round_trip(isolated_client):
    client, _, _, config_path = isolated_client

    initial_response = client.get("/api/config")
    assert initial_response.status_code == 200
    initial_payload = initial_response.json()
    assert initial_payload["port"] == 8000

    update_response = client.put(
        "/api/config",
        json={
            "host": "127.0.0.1",
            "port": 8012,
            "debug": True,
            "enable_push": True,
            "default_suspect_threshold": 210,
            "work_order_auto_reminder_enabled": True,
            "work_order_auto_reminder_interval_seconds": 180,
            "work_order_auto_reminder_quiet_hours_start": "23:00",
            "work_order_auto_reminder_quiet_hours_end": "07:00",
        },
    )
    assert update_response.status_code == 200
    updated_payload = update_response.json()
    assert updated_payload["host"] == "127.0.0.1"
    assert updated_payload["port"] == 8012
    assert updated_payload["default_suspect_threshold"] == 210
    assert updated_payload["work_order_auto_reminder_enabled"] is True
    assert updated_payload["work_order_auto_reminder_interval_seconds"] == 180
    assert updated_payload["work_order_auto_reminder_quiet_hours_start"] == "23:00"
    assert updated_payload["work_order_auto_reminder_quiet_hours_end"] == "07:00"

    second_read = client.get("/api/config")
    assert second_read.status_code == 200
    assert second_read.json()["enable_push"] is True

    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["port"] == 8012
    assert saved["host"] == "127.0.0.1"
    assert saved["work_order_auto_reminder_enabled"] is True
    assert saved["work_order_auto_reminder_interval_seconds"] == 180
    assert saved["work_order_auto_reminder_quiet_hours_start"] == "23:00"
    assert saved["work_order_auto_reminder_quiet_hours_end"] == "07:00"


def test_system_config_update_honors_runtime_config_env_path(isolated_client, monkeypatch):
    client, _, _, _ = isolated_client
    runtime_config_path = Path.cwd() / "build" / "pytest-temp" / f"runtime-config-{uuid.uuid4().hex}.json"
    monkeypatch.setenv("ELEVATOR_MONITOR_CONFIG_PATH", str(runtime_config_path))

    try:
        update_response = client.put(
            "/api/config",
            json={
                "host": "127.0.0.1",
                "port": 8015,
                "enable_push": True,
            },
        )

        assert update_response.status_code == 200
        assert runtime_config_path.exists() is True

        saved = json.loads(runtime_config_path.read_text(encoding="utf-8"))
        assert saved["port"] == 8015
        assert saved["host"] == "127.0.0.1"
        assert saved["enable_push"] is True
    finally:
        runtime_config_path.unlink(missing_ok=True)
