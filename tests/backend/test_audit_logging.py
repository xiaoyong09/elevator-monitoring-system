import json
import shutil
import sys
import uuid
import builtins
from pathlib import Path

from fastapi.testclient import TestClient
import pytest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.assignees import set_assignee_db  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.api.work_orders import set_work_order_service  # noqa: E402
from backend.models.alarm import create_trap_alarm  # noqa: E402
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


def read_audit_lines(log_dir: Path) -> list[dict]:
    log_path = log_dir / "audit.log"
    assert log_path.exists() is True
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.fixture
def audit_client():
    temp_dir = make_test_dir("audit-log")
    db_path = temp_dir / "audit.db"
    log_dir = temp_dir / "logs"

    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        log_path=str(log_dir),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
    )
    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)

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
    set_work_order_service(elevator_service.work_order_service)

    client = TestClient(main_module.app)

    try:
        yield client, db_service, alarm_service, elevator_service, log_dir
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
        set_assignee_db(previous["db_service"])
        set_work_order_service(previous["elevator_service"].work_order_service if previous["elevator_service"] else None)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_config_update_writes_lightweight_audit_log(audit_client):
    client, _, _, _, log_dir = audit_client

    response = client.put(
        "/api/config",
        json={
            "enable_push": True,
            "default_suspect_threshold": 210,
        },
    )

    assert response.status_code == 200

    events = read_audit_lines(log_dir)
    assert events[-1]["action"] == "config.update"
    assert set(events[-1]["details"]["changed_fields"]) == {"enable_push", "default_suspect_threshold"}


def test_monitor_start_stop_write_lightweight_audit_log(audit_client, monkeypatch):
    client, _, _, elevator_service, log_dir = audit_client
    elevator = elevator_service.create_elevator(
        name="Audit Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/audit",
        location="Audit Lobby",
    )

    class FakeMonitor:
        def __init__(self, _config):
            self._callbacks = {}

        def set_door_roi(self, *_args, **_kwargs):
            return None

        def add_mask_roi(self, *_args, **_kwargs):
            return None

        def set_detection_roi(self, *_args, **_kwargs):
            return None

        def set_floor_display_roi(self, *_args, **_kwargs):
            return None

        def register_callback(self, event, callback):
            self._callbacks[event] = callback

        def connect(self):
            return True

        def start(self):
            return None

        def stop(self):
            return None

        def disconnect(self):
            return None

    monkeypatch.setattr("backend.services.elevator_service.ElevatorMonitor", FakeMonitor)

    start_response = client.post(f"/api/elevators/{elevator.id}/start")
    stop_response = client.post(f"/api/elevators/{elevator.id}/stop")

    assert start_response.status_code == 200
    assert stop_response.status_code == 200

    events = read_audit_lines(log_dir)
    actions = [item["action"] for item in events]
    assert "monitor.start" in actions
    assert "monitor.stop" in actions


def test_alarm_handle_actions_write_lightweight_audit_log(audit_client):
    client, db_service, _, elevator_service, log_dir = audit_client
    elevator = elevator_service.create_elevator(
        name="Audit Alarm Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-audit",
        location="Audit Alarm Lobby",
    )
    alarm = create_trap_alarm(elevator)
    db_service.save_alarm(alarm)

    start_handle_response = client.post(
        f"/api/alarms/{alarm.id}/start-handle",
        json={"handler": "tester", "note": "accepted"},
    )
    resolve_response = client.post(
        f"/api/alarms/{alarm.id}/resolve",
        json={"handler": "tester", "note": "resolved"},
    )
    close_response = client.post(f"/api/alarms/{alarm.id}/close")

    assert start_handle_response.status_code == 200
    assert resolve_response.status_code == 200
    assert close_response.status_code == 200

    events = read_audit_lines(log_dir)
    actions = [item["action"] for item in events]
    assert "alarm.start_handle" in actions
    assert "alarm.resolve" in actions
    assert "alarm.close" in actions


def test_audit_log_api_lists_latest_events_with_filters(audit_client):
    client, _, _, _, log_dir = audit_client

    client.put(
        "/api/config",
        json={
            "enable_push": True,
            "default_suspect_threshold": 210,
        },
    )
    client.put(
        "/api/config",
        json={
            "alarm_cooldown": 150,
        },
    )

    response = client.get(
        "/api/audit/logs",
        params={
            "resource_type": "system_config",
            "action": "config.update",
            "limit": 10,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] >= 2
    assert payload["applied_filters"]["resource_type"] == "system_config"
    assert payload["applied_filters"]["action"] == "config.update"
    assert payload["items"][0]["action"] == "config.update"
    assert payload["items"][0]["resource_type"] == "system_config"
    assert "changed_fields" in payload["items"][0]["details"]
    assert read_audit_lines(log_dir)[-1]["action"] == "config.update"

    localized_query_response = client.get(
        "/api/audit/logs",
        params={
            "query": "系统配置更新",
            "limit": 10,
        },
    )

    assert localized_query_response.status_code == 200
    localized_payload = localized_query_response.json()
    assert localized_payload["total"] >= 2
    assert all(item["action"] == "config.update" for item in localized_payload["items"])


def test_audit_log_api_filters_by_exact_resource_id(audit_client):
    client, db_service, _, elevator_service, _ = audit_client
    elevator = elevator_service.create_elevator(
        name="Audit Filter Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-audit-filter",
        location="Audit Alarm Lobby",
    )
    alarm = create_trap_alarm(elevator)
    db_service.save_alarm(alarm)

    response = client.post(
        f"/api/alarms/{alarm.id}/start-handle",
        json={"handler": "tester", "note": "accepted"},
    )
    assert response.status_code == 200

    filtered = client.get(
        "/api/audit/logs",
        params={
            "resource_type": "alarm",
            "resource_id": alarm.id,
            "limit": 10,
        },
    )

    assert filtered.status_code == 200
    payload = filtered.json()
    assert payload["applied_filters"]["resource_id"] == alarm.id
    assert payload["total"] >= 1
    assert all(item["resource_id"] == alarm.id for item in payload["items"])


def test_audit_log_api_filters_by_date_range(audit_client):
    client, _, _, _, _ = audit_client
    from backend.services.audit_service import append_audit_event

    append_audit_event(
        main_module.system_config,
        request=None,
        action="config.update",
        resource_type="system_config",
        resource_id="config-1",
        resource_name="System Config",
        details={"changed_fields": ["enable_push"]},
        timestamp="2026-05-07T08:00:00",
    )
    append_audit_event(
        main_module.system_config,
        request=None,
        action="config.update",
        resource_type="system_config",
        resource_id="config-2",
        resource_name="System Config",
        details={"changed_fields": ["alarm_cooldown"]},
        timestamp="2026-05-09T11:30:00",
    )
    append_audit_event(
        main_module.system_config,
        request=None,
        action="config.update",
        resource_type="system_config",
        resource_id="config-3",
        resource_name="System Config",
        details={"changed_fields": ["default_suspect_threshold"]},
        timestamp="2026-05-10T09:15:00",
    )

    response = client.get(
        "/api/audit/logs",
        params={
            "start_date": "2026-05-08",
            "end_date": "2026-05-09",
            "limit": 10,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["applied_filters"]["start_date"] == "2026-05-08"
    assert payload["applied_filters"]["end_date"] == "2026-05-09"
    assert [item["resource_id"] for item in payload["items"]] == ["config-2"]


def test_work_order_lifecycle_writes_audit_events_and_supports_exact_filters(audit_client, monkeypatch):
    client, _, _, elevator_service, log_dir = audit_client
    elevator = elevator_service.create_elevator(
        name="Audit Work Order Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-audit",
        location="Audit Work Order Lobby",
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    elevator_service.process_pending_alarm_jobs()

    work_order = client.get("/api/work-orders").json()[0]

    assignee = client.post(
        "/api/assignees",
        json={
            "name": "Dispatch One",
            "phone": "13800138000",
            "wechat_openid": "openid-dispatch-one",
        },
    ).json()

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda current_work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": f"audit-dispatch-{current_work_order.id}",
        },
    )

    assign_response = client.post(
        f"/api/work-orders/{work_order['id']}/assign",
        json={
            "assignee_id": assignee["id"],
            "notify": True,
            "note": "assigned to field team",
            "operator_name": "dispatcher",
        },
    )
    status_response = client.post(
        f"/api/work-orders/{work_order['id']}/status",
        json={
            "status": "handling",
            "note": "crew acknowledged",
            "operator_name": "field-agent",
        },
    )
    note_response = client.post(
        f"/api/work-orders/{work_order['id']}/notes",
        json={
            "note": "arrived on site",
            "operator_name": "field-agent",
        },
    )
    remind_response = client.post(
        f"/api/work-orders/{work_order['id']}/remind",
        json={
            "note": "follow up push",
            "operator_name": "dispatcher",
        },
    )

    assert assign_response.status_code == 200
    assert status_response.status_code == 200
    assert note_response.status_code == 200
    assert remind_response.status_code == 200

    filtered = client.get(
        "/api/audit/logs",
        params={
            "resource_type": "work_order",
            "resource_id": work_order["id"],
            "limit": 20,
        },
    )

    assert filtered.status_code == 200
    payload = filtered.json()
    assert payload["applied_filters"]["resource_type"] == "work_order"
    assert payload["applied_filters"]["resource_id"] == work_order["id"]
    assert payload["total"] >= 6
    assert all(item["resource_type"] == "work_order" for item in payload["items"])
    assert all(item["resource_id"] == work_order["id"] for item in payload["items"])

    actions = {item["action"] for item in payload["items"]}
    assert {
        "work_order.create",
        "work_order.assign",
        "work_order.dispatch",
        "work_order.update_status",
        "work_order.note",
        "work_order.remind",
    }.issubset(actions)

    assign_event = next(item for item in read_audit_lines(log_dir) if item["action"] == "work_order.assign")
    assert assign_event["actor"]["client_host"]
    assert assign_event["details"]["to_assignee_name"] == "Dispatch One"


def test_failed_work_order_reminder_writes_failed_audit_result(audit_client):
    client, _, _, elevator_service, log_dir = audit_client
    elevator = elevator_service.create_elevator(
        name="Audit Disabled WeChat Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-audit-wechat-disabled",
        location="Audit Disabled Lobby",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "Audit Disabled Receiver",
            "phone": "13800138001",
            "wechat_openid": "openid-audit-disabled",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    elevator_service.process_pending_alarm_jobs()
    work_order = client.get("/api/work-orders").json()[0]

    remind_response = client.post(
        f"/api/work-orders/{work_order['id']}/remind",
        json={"note": "follow up while wechat disabled", "operator_name": "dispatcher"},
    )

    assert remind_response.status_code == 200
    remind_event = next(
        item for item in read_audit_lines(log_dir)
        if item["action"] == "work_order.remind"
    )
    assert remind_event["result"] == "failed"
    assert remind_event["details"]["success"] is False
    assert remind_event["details"]["message_error"] == "wechat_disabled"


def test_append_audit_event_does_not_import_backend_main(monkeypatch):
    from backend.services.audit_service import append_audit_event

    temp_dir = make_test_dir("audit-import-guard")
    system_config = SystemConfig(log_path="./logs", auth_enabled=False)
    monkeypatch.chdir(temp_dir)

    real_import = builtins.__import__

    def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "backend.main":
            raise AssertionError("backend.main import should not be required for audit logging")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", guarded_import)

    try:
        log_path = append_audit_event(
            system_config,
            request=None,
            action="config.update",
            resource_type="system_config",
            resource_id="system",
            resource_name="system.json",
            details={"changed_fields": ["enable_push"]},
        )

        assert log_path.name == "audit.log"
        assert log_path.parent == (temp_dir / "logs").resolve()
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_backfill_work_order_audit_replays_missing_timeline_into_audit_log(audit_client):
    from backend.models.work_order import WorkOrder
    from scripts.backfill_work_order_audit import backfill_work_order_audit

    _, db_service, _, _, log_dir = audit_client
    work_order = WorkOrder(
        id="legacy-work-order-1",
        alarm_id="alarm-legacy-1",
        elevator_id="elevator-legacy-1",
        elevator_name="Legacy Tower",
        work_order_type="trap",
        notes="legacy closed loop",
    )
    work_order.timeline = [
        {
            "type": "created",
            "at": "2026-05-01T10:00:00",
            "note": "legacy import create",
        },
        {
            "type": "assignment",
            "at": "2026-05-01T10:03:00",
            "to_assignee_name": "Field Owner",
            "notified": True,
        },
        {
            "type": "status",
            "at": "2026-05-01T10:05:00",
            "from_status": "pending",
            "to_status": "handling",
            "operator_name": "dispatcher",
        },
    ]
    db_service.save_work_order(work_order)

    result = backfill_work_order_audit(
        db_path=db_service.db_path,
        log_path=log_dir,
    )

    assert result["processed_count"] == 1
    assert result["skipped_existing_count"] == 0
    assert result["events_written"] == 3

    events = [item for item in read_audit_lines(log_dir) if item["resource_id"] == work_order.id]
    assert [item["action"] for item in events] == [
        "work_order.create",
        "work_order.assign",
        "work_order.update_status",
    ]
    assert [item["timestamp"] for item in events] == [
        "2026-05-01T10:00:00",
        "2026-05-01T10:03:00",
        "2026-05-01T10:05:00",
    ]
    assert all(item["details"]["backfilled"] is True for item in events)
    assert events[1]["details"]["to_assignee_name"] == "Field Owner"


def test_backfill_work_order_audit_skips_work_orders_that_already_have_audit(audit_client):
    from backend.models.work_order import WorkOrder
    from backend.models.config import SystemConfig
    from backend.services.audit_service import append_audit_event
    from scripts.backfill_work_order_audit import backfill_work_order_audit

    _, db_service, _, _, log_dir = audit_client
    work_order = WorkOrder(
        id="legacy-work-order-2",
        alarm_id="alarm-legacy-2",
        elevator_id="elevator-legacy-2",
        elevator_name="Legacy Tower 2",
        work_order_type="trap",
    )
    work_order.timeline = [
        {
            "type": "created",
            "at": "2026-05-01T11:00:00",
        },
    ]
    db_service.save_work_order(work_order)

    append_audit_event(
        SystemConfig(db_path=str(db_service.db_path), log_path=str(log_dir)),
        request=None,
        action="work_order.create",
        resource_type="work_order",
        resource_id=work_order.id,
        resource_name=work_order.elevator_name,
        details={"backfilled": False},
        timestamp="2026-05-01T11:00:00",
    )

    result = backfill_work_order_audit(
        db_path=db_service.db_path,
        log_path=log_dir,
    )

    assert result["processed_count"] == 0
    assert result["skipped_existing_count"] == 1
    assert result["events_written"] == 0

    events = [item for item in read_audit_lines(log_dir) if item["resource_id"] == work_order.id]
    assert len(events) == 1
