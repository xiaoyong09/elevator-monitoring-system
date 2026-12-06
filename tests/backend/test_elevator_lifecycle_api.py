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
from backend.api.assignees import set_assignee_db  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevator_lifecycle import set_elevator_lifecycle_service  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.api.work_orders import set_work_order_service  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.runtime_context import RuntimeContext, bind_runtime, get_runtime_optional  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_lifecycle_service import ElevatorLifecycleService  # noqa: E402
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
def lifecycle_client():
    temp_dir = make_test_dir("elevator-lifecycle")
    db_path = temp_dir / "lifecycle.db"
    log_dir = temp_dir / "logs"

    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        log_path=str(log_dir),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )
    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)
    lifecycle_service = ElevatorLifecycleService(
        db_service,
        elevator_service=elevator_service,
        alarm_service=alarm_service,
        work_order_service=elevator_service.work_order_service,
    )

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "elevator_lifecycle_service": main_module.elevator_lifecycle_service,
        "system_config": main_module.system_config,
        "app_runtime": get_runtime_optional(main_module.app),
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = None
    main_module.elevator_service = elevator_service
    main_module.elevator_lifecycle_service = lifecycle_service
    main_module.system_config = system_config

    runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        voice_service=None,
        elevator_service=elevator_service,
        work_order_service=elevator_service.work_order_service,
        elevator_lifecycle_service=lifecycle_service,
    )
    bind_runtime(main_module.app, runtime)
    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_elevator_lifecycle_service(lifecycle_service)
    set_config(system_config)
    set_assignee_db(db_service)
    set_work_order_service(elevator_service.work_order_service)

    try:
        yield TestClient(main_module.app), elevator_service, log_dir
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.elevator_lifecycle_service = previous["elevator_lifecycle_service"]
        main_module.system_config = previous["system_config"]
        if previous["app_runtime"] is not None:
            bind_runtime(main_module.app, previous["app_runtime"])
        elif hasattr(main_module.app.state, "runtime"):
            delattr(main_module.app.state, "runtime")
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_elevator_lifecycle_service(previous["elevator_lifecycle_service"])
        set_config(previous["system_config"])
        set_assignee_db(previous["db_service"])
        set_work_order_service(previous["elevator_service"].work_order_service if previous["elevator_service"] else None)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_lifecycle_api_crud_filters_due_and_soft_delete(lifecycle_client):
    client, elevator_service, _ = lifecycle_client
    elevator = elevator_service.create_elevator(
        name="Lifecycle Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/lifecycle",
        location="North Lobby",
    )
    yesterday = (datetime.now() - timedelta(days=1)).date().isoformat()

    create_response = client.post(
        "/api/elevator-lifecycle/events",
        json={
            "elevator_id": elevator.id,
            "stage": "maintenance",
            "title": "季度维保",
            "status": "pending",
            "due_at": yesterday,
            "responsible_party": "物业工程部",
            "vendor": "安维维保",
            "certificate_no": "MAINT-2026-001",
            "attachments": ["maintenance.pdf"],
        },
        headers={"X-Operator-Token": "secret-token"},
    )

    assert create_response.status_code == 200
    created = create_response.json()
    assert created["due_state"] == "overdue"
    assert created["stage_label"] == "维保"

    overview = client.get(
        "/api/elevator-lifecycle",
        params={"due_state": "overdue", "keyword": "安维"},
    )
    assert overview.status_code == 200
    overview_payload = overview.json()
    assert overview_payload["summary"]["overdue_count"] == 1
    assert overview_payload["items"][0]["elevator"]["id"] == elevator.id
    assert overview_payload["items"][0]["next_due_event"]["id"] == created["id"]
    assert overview_payload["risk_queue"][0]["event"]["id"] == created["id"]

    update_response = client.put(
        f"/api/elevator-lifecycle/events/{created['id']}",
        json={"status": "completed", "completed_at": datetime.now().date().isoformat()},
        headers={"X-Operator-Token": "secret-token"},
    )
    assert update_response.status_code == 200
    assert update_response.json()["due_state"] == "completed"

    after_update = client.get(
        "/api/elevator-lifecycle",
        params={"due_state": "overdue"},
    ).json()
    assert after_update["items"] == []

    delete_response = client.delete(
        f"/api/elevator-lifecycle/events/{created['id']}",
        headers={"X-Operator-Token": "secret-token"},
    )
    assert delete_response.status_code == 200

    detail = client.get(f"/api/elevator-lifecycle/{elevator.id}")
    assert detail.status_code == 200
    assert detail.json()["events"] == []


def test_lifecycle_api_requires_write_token(lifecycle_client):
    client, elevator_service, _ = lifecycle_client
    elevator = elevator_service.create_elevator(
        name="Protected Lifecycle Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/protected",
    )

    response = client.post(
        "/api/elevator-lifecycle/events",
        json={
            "elevator_id": elevator.id,
            "stage": "inspection",
            "title": "年度检验",
        },
    )

    assert response.status_code == 401


def test_lifecycle_api_rejects_missing_elevator(lifecycle_client):
    client, _, _ = lifecycle_client

    response = client.post(
        "/api/elevator-lifecycle/events",
        json={
            "elevator_id": "missing-elevator",
            "stage": "maintenance",
            "title": "不存在电梯维保",
        },
        headers={"X-Operator-Token": "secret-token"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "elevator_not_found"


def test_lifecycle_api_rejects_invalid_dates_and_clears_stale_completion(lifecycle_client):
    client, elevator_service, _ = lifecycle_client
    elevator = elevator_service.create_elevator(
        name="Date Guard Lifecycle Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/date-guard",
    )
    today = datetime.now().date()
    yesterday = today - timedelta(days=1)

    invalid_response = client.post(
        "/api/elevator-lifecycle/events",
        json={
            "elevator_id": elevator.id,
            "stage": "maintenance",
            "title": "错误日期维保",
            "status": "pending",
            "occurred_at": today.isoformat(),
            "due_at": yesterday.isoformat(),
        },
        headers={"X-Operator-Token": "secret-token"},
    )
    assert invalid_response.status_code == 400
    assert invalid_response.json()["detail"] == "due_before_occurred"

    created = client.post(
        "/api/elevator-lifecycle/events",
        json={
            "elevator_id": elevator.id,
            "stage": "inspection",
            "title": "已完成年检",
            "status": "completed",
            "occurred_at": today.isoformat(),
            "due_at": today.isoformat(),
        },
        headers={"X-Operator-Token": "secret-token"},
    )
    assert created.status_code == 200
    created_payload = created.json()
    assert created_payload["completed_at"] is not None
    assert created_payload["due_state"] == "completed"

    reopened = client.put(
        f"/api/elevator-lifecycle/events/{created_payload['id']}",
        json={"status": "pending"},
        headers={"X-Operator-Token": "secret-token"},
    )
    assert reopened.status_code == 200
    reopened_payload = reopened.json()
    assert reopened_payload["completed_at"] is None
    assert reopened_payload["due_state"] == "upcoming"


def test_lifecycle_writes_audit_events(lifecycle_client):
    client, elevator_service, log_dir = lifecycle_client
    elevator = elevator_service.create_elevator(
        name="Audit Lifecycle Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/audit-lifecycle",
    )

    created = client.post(
        "/api/elevator-lifecycle/events",
        json={
            "elevator_id": elevator.id,
            "stage": "operation",
            "title": "正式投运",
            "status": "completed",
        },
        headers={"X-Operator-Token": "secret-token"},
    ).json()
    client.put(
        f"/api/elevator-lifecycle/events/{created['id']}",
        json={"notes": "已完成现场确认"},
        headers={"X-Operator-Token": "secret-token"},
    )
    client.delete(
        f"/api/elevator-lifecycle/events/{created['id']}",
        headers={"X-Operator-Token": "secret-token"},
    )

    actions = [item["action"] for item in read_audit_lines(log_dir)]
    assert actions == [
        "elevator_lifecycle.create",
        "elevator_lifecycle.update",
        "elevator_lifecycle.delete",
    ]

    filtered = client.get(
        "/api/audit/logs",
        params={
            "resource_type": "elevator_lifecycle",
            "query": "生命周期更新",
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
