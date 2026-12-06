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
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.api.work_orders import set_work_order_service  # noqa: E402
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


def drain_alarm_jobs(elevator_service: ElevatorService):
    elevator_service.process_pending_alarm_jobs()


@pytest.fixture
def work_order_client():
    temp_dir = make_test_dir("work-order")
    db_path = temp_dir / "work-order.db"

    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        wechat_enabled=True,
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
        yield client, elevator_service, temp_dir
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


def test_can_create_and_list_assignees(work_order_client):
    client, _, _ = work_order_client

    create_response = client.post(
        "/api/assignees",
        json={
            "name": "张三",
            "phone": "13800138000",
            "wechat_openid": "openid-zhangsan",
            "notes": "白班值守",
        },
    )

    assert create_response.status_code == 200
    assignee = create_response.json()
    assert assignee["name"] == "张三"

    list_response = client.get("/api/assignees")
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1


def test_elevator_can_bind_assignee(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="绑定测试电梯",
        rtsp_url="rtsp://127.0.0.1:8554/bind",
        location="大厅",
    )

    assignee = client.post(
        "/api/assignees",
        json={
            "name": "李四",
            "phone": "13900139000",
            "wechat_openid": "openid-lisi",
        },
    ).json()

    update_response = client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    assert update_response.status_code == 200
    assert update_response.json()["assignee_id"] == assignee["id"]


def test_alarm_creates_work_order_with_assignee(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="工单测试电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order",
        location="大厅",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "王五",
            "phone": "13700137000",
            "wechat_openid": "openid-wangwu",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    work_orders_response = client.get("/api/work-orders")
    assert work_orders_response.status_code == 200
    work_orders = work_orders_response.json()
    assert len(work_orders) == 1
    assert work_orders[0]["elevator_id"] == elevator.id
    assert work_orders[0]["assignee_id"] == assignee["id"]


def test_work_order_records_failed_message_status_when_openid_missing(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="工单测试电梯-无openid",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-2",
        location="大厅",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "赵六",
            "phone": "13600136000",
            "wechat_openid": "",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    work_order = client.get("/api/work-orders").json()[0]
    assert work_order["message_status"] == "failed"
    assert work_order["message_error"] == "missing_openid"


def test_work_order_records_notified_status_when_wechat_push_succeeds(work_order_client, monkeypatch):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="工单测试电梯-推送成功",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-3",
        location="大厅",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "钱七",
            "phone": "13500135000",
            "wechat_openid": "openid-qianqi",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": "wechat-msg-1",
        },
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    work_order = client.get("/api/work-orders").json()[0]
    assert work_order["status"] == "notified"
    assert work_order["message_status"] == "success"
    assert work_order["message_id"] == "wechat-msg-1"


def test_work_order_list_supports_date_range_filters(work_order_client):
    client, elevator_service, _ = work_order_client
    first_elevator = elevator_service.create_elevator(
        name="日期筛选电梯-1",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-date-1",
        location="A1",
    )
    second_elevator = elevator_service.create_elevator(
        name="日期筛选电梯-2",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-date-2",
        location="A2",
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": first_elevator.id})())
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": second_elevator.id})())
    drain_alarm_jobs(elevator_service)

    work_orders = elevator_service.work_order_service.get_work_orders(limit=10)
    work_order_by_elevator = {item.elevator_id: item for item in work_orders}
    first_work_order = work_order_by_elevator[first_elevator.id]
    second_work_order = work_order_by_elevator[second_elevator.id]

    first_work_order.created_at = datetime(2026, 5, 8, 10, 0, 0)
    first_work_order.updated_at = datetime(2026, 5, 9, 11, 0, 0)
    first_work_order.last_reminded_at = datetime(2026, 5, 9, 12, 0, 0)
    first_work_order.resolved_at = datetime(2026, 5, 10, 13, 0, 0)
    elevator_service.work_order_service.work_order_repository.save(first_work_order)

    second_work_order.created_at = datetime(2026, 5, 10, 9, 0, 0)
    second_work_order.updated_at = datetime(2026, 5, 10, 9, 30, 0)
    second_work_order.last_reminded_at = None
    second_work_order.resolved_at = None
    elevator_service.work_order_service.work_order_repository.save(second_work_order)

    created_payload = client.get(
        "/api/work-orders",
        params={
            "date_field": "created_at",
            "start_date": "2026-05-08",
            "end_date": "2026-05-08",
        },
    ).json()
    assert [item["id"] for item in created_payload] == [first_work_order.id]

    reminded_payload = client.get(
        "/api/work-orders",
        params={
            "date_field": "last_reminded_at",
            "start_date": "2026-05-09",
            "end_date": "2026-05-09",
        },
    ).json()
    assert [item["id"] for item in reminded_payload] == [first_work_order.id]

    activity_payload = client.get(
        "/api/work-orders",
        params={
            "date_field": "activity",
            "start_date": "2026-05-10",
            "end_date": "2026-05-10",
        },
    ).json()
    assert [item["id"] for item in activity_payload] == [second_work_order.id, first_work_order.id]


def test_work_order_list_supports_open_status_filter(work_order_client):
    client, elevator_service, _ = work_order_client
    first_elevator = elevator_service.create_elevator(
        name="待闭环筛选电梯-1",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-open-1",
        location="B1",
    )
    second_elevator = elevator_service.create_elevator(
        name="待闭环筛选电梯-2",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-open-2",
        location="B2",
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": first_elevator.id})())
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": second_elevator.id})())
    drain_alarm_jobs(elevator_service)

    work_orders = elevator_service.work_order_service.get_work_orders(limit=10)
    work_order_by_elevator = {item.elevator_id: item for item in work_orders}
    open_work_order = work_order_by_elevator[first_elevator.id]
    closed_work_order = work_order_by_elevator[second_elevator.id]

    open_work_order.status = open_work_order.status.HANDLING
    closed_work_order.status = closed_work_order.status.CLOSED
    elevator_service.work_order_service.work_order_repository.save(open_work_order)
    elevator_service.work_order_service.work_order_repository.save(closed_work_order)

    payload = client.get("/api/work-orders", params={"status": "open"}).json()

    assert [item["id"] for item in payload] == [open_work_order.id]
    assert payload[0]["status"] == "handling"


def test_work_order_list_filters_by_elevator_id(work_order_client):
    client, elevator_service, _ = work_order_client
    first_elevator = elevator_service.create_elevator(
        name="电梯筛选工单-1",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-elevator-1",
        location="C1",
    )
    second_elevator = elevator_service.create_elevator(
        name="电梯筛选工单-2",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-elevator-2",
        location="C2",
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": first_elevator.id})())
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": second_elevator.id})())
    drain_alarm_jobs(elevator_service)

    payload = client.get(
        "/api/work-orders",
        params={"elevator_id": second_elevator.id},
    ).json()

    assert len(payload) == 1
    assert payload[0]["elevator_id"] == second_elevator.id


def test_work_order_list_normalizes_legacy_open_status(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="旧状态兼容电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-legacy-open",
        location="B3",
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders(limit=1)[0]

    with elevator_service.db._get_connection(write=True) as conn:
        conn.execute(
            "UPDATE work_orders SET status = ? WHERE id = ?",
            ("open", work_order.id),
        )

    response = client.get("/api/work-orders")

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["id"] == work_order.id
    assert payload[0]["status"] == "pending"


def test_work_order_service_uses_repository_contract():
    from backend.models.alarm import create_trap_alarm
    from backend.services.work_order_service import WorkOrderService

    saved = []

    class WorkOrderRepositoryStub:
        def save(self, work_order):
            saved.append(work_order)
            return True

        def get(self, work_order_id):
            return saved[0] if saved and saved[0].id == work_order_id else None

        def list(self, **filters):
            return list(saved)

    service = WorkOrderService(db_service=None, work_order_repository=WorkOrderRepositoryStub())
    alarm = create_trap_alarm(
        type("ElevatorStub", (), {"id": "elevator-1", "name": "Elevator 1", "location": "Lobby"})()
    )

    work_order = service.create_work_order(alarm)

    assert saved == [work_order]
    assert service.get_work_order(work_order.id) is work_order
    assert service.get_work_orders() == [work_order]


def test_work_order_can_be_assigned_and_notified_via_action_api(work_order_client, monkeypatch):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="待派发工单电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-assign",
        location="大厅",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "派单员甲",
            "phone": "13500001111",
            "wechat_openid": "openid-dispatch-1",
        },
    ).json()

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = client.get("/api/work-orders").json()[0]

    # No assignee assigned to elevator, so work order starts in blocked state
    assert work_order["status"] == "blocked"

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": "wechat-dispatch-1",
        },
    )

    assign_response = client.post(
        f"/api/work-orders/{work_order['id']}/assign",
        json={
            "assignee_id": assignee["id"],
            "notify": True,
            "note": "改派到现场值守",
            "operator_name": "调度员A",
        },
    )

    assert assign_response.status_code == 200
    payload = assign_response.json()
    assert payload["assignee_id"] == assignee["id"]
    assert payload["assignee_name"] == "派单员甲"
    assert payload["status"] == "notified"
    assert payload["message_status"] == "success"
    assert payload["message_id"] == "wechat-dispatch-1"
    assert payload["notes"] == "改派到现场值守"
    assert any(item["type"] == "assignment" for item in payload["timeline"])
    assert any(item["type"] == "dispatch" for item in payload["timeline"])


def test_work_order_enforces_status_transitions_and_persists_notes(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="状态流转电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-transition",
        location="南门",
    )
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = client.get("/api/work-orders").json()[0]

    # Work order starts blocked (no assignee); assign one to unblock it
    assignee = client.post(
        "/api/assignees",
        json={"name": "????", "phone": "13500002222", "wechat_openid": "openid-transition"},
    ).json()
    client.post(
        f"/api/work-orders/{work_order['id']}/assign",
        json={"assignee_id": assignee["id"], "notify": False},
    )
    work_order = client.get(f"/api/work-orders/{work_order['id']}").json()
    assert work_order["status"] == "pending"

    invalid_response = client.post(
        f"/api/work-orders/{work_order['id']}/status",
        json={"status": "closed", "note": "直接关闭"},
    )
    assert invalid_response.status_code == 400

    handling_response = client.post(
        f"/api/work-orders/{work_order['id']}/status",
        json={"status": "handling", "note": "现场已接单", "operator_name": "值班员B"},
    )
    assert handling_response.status_code == 200
    assert handling_response.json()["status"] == "handling"

    note_response = client.post(
        f"/api/work-orders/{work_order['id']}/notes",
        json={"note": "已到机房排查", "operator_name": "值班员B"},
    )
    assert note_response.status_code == 200
    assert note_response.json()["notes"] == "已到机房排查"

    resolved_response = client.post(
        f"/api/work-orders/{work_order['id']}/status",
        json={"status": "resolved", "note": "已恢复运行"},
    )
    assert resolved_response.status_code == 200
    assert resolved_response.json()["status"] == "resolved"
    assert resolved_response.json()["resolved_at"]

    closed_response = client.post(
        f"/api/work-orders/{work_order['id']}/status",
        json={"status": "closed", "note": "回单关闭"},
    )
    assert closed_response.status_code == 200
    payload = closed_response.json()
    assert payload["status"] == "closed"
    assert payload["notes"] == "回单关闭"
    assert any(item["type"] == "note" for item in payload["timeline"])
    status_transitions = [item["to_status"] for item in payload["timeline"] if item["type"] == "status"]
    # The last three status transitions should be handling -> resolved -> closed
    assert status_transitions[-3:] == [
        "handling",
        "resolved",
        "closed",
    ]


def test_work_order_exposes_overdue_state_and_reminder_action(work_order_client, monkeypatch):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="超时提醒电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-remind",
        location="B1",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "提醒接收人",
            "phone": "13600002222",
            "wechat_openid": "openid-remind-1",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": f"wechat-remind-{work_order.id}",
        },
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders()[0]
    work_order.updated_at = work_order.updated_at.replace(year=work_order.updated_at.year - 1)
    elevator_service.work_order_service.work_order_repository.save(work_order)

    listed = client.get("/api/work-orders").json()[0]
    assert listed["is_overdue"] is True
    assert listed["timeout_due_at"]
    assert listed["timeout_minutes"] > 0

    remind_response = client.post(
        f"/api/work-orders/{listed['id']}/remind",
        json={"note": "超时未响应，重新催办", "operator_name": "调度员C"},
    )

    assert remind_response.status_code == 200
    payload = remind_response.json()
    assert payload["reminder_count"] == 1
    assert payload["last_reminded_at"]
    assert payload["message_status"] == "success"
    assert payload["notes"] == "超时未响应，重新催办"
    assert any(item["type"] == "reminder" for item in payload["timeline"])


def test_work_order_service_can_run_automatic_overdue_reminders_once(work_order_client, monkeypatch):
    client, elevator_service, _ = work_order_client
    elevator_service.work_order_service.config.wechat_app_id = "wx-auto-remind"
    elevator_service.work_order_service.config.wechat_app_secret = "secret-auto-remind"
    elevator_service.work_order_service.config.wechat_template_id_trap = "tpl-trap-auto-remind"
    elevator_service.work_order_service.config.wechat_template_id_door_block = "tpl-door-auto-remind"
    elevator = elevator_service.create_elevator(
        name="自动催办电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-auto-remind",
        location="C1",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "自动催办接收人",
            "phone": "13600003333",
            "wechat_openid": "openid-auto-remind-1",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    message_counter = {"value": 0}

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": f"auto-remind-{message_counter.__setitem__('value', message_counter['value'] + 1) or message_counter['value']}",
        },
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders()[0]
    work_order.updated_at = work_order.updated_at.replace(year=work_order.updated_at.year - 1)
    elevator_service.work_order_service.work_order_repository.save(work_order)

    result = elevator_service.work_order_service.run_overdue_reminders()
    assert result["processed_count"] == 1
    assert result["processed_ids"] == [work_order.id]

    refreshed = client.get("/api/work-orders").json()[0]
    assert refreshed["reminder_count"] == 1
    assert refreshed["is_overdue"] is False
    assert any(
        item["type"] == "reminder" and item["operator_name"] == "system:auto-reminder"
        for item in refreshed["timeline"]
    )

    second_result = elevator_service.work_order_service.run_overdue_reminders()
    assert second_result["processed_count"] == 0


def test_work_order_service_skips_automatic_overdue_reminders_when_wechat_disabled(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator_service.work_order_service.config.wechat_enabled = False
    elevator = elevator_service.create_elevator(
        name="自动催办微信关闭电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-auto-remind-wechat-disabled",
        location="C1-disabled",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "自动催办关闭接收人",
            "phone": "13600003336",
            "wechat_openid": "openid-auto-remind-disabled",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders()[0]
    work_order.updated_at = work_order.updated_at.replace(year=work_order.updated_at.year - 1)
    elevator_service.work_order_service.work_order_repository.save(work_order)

    result = elevator_service.work_order_service.run_overdue_reminders()

    assert result["processed_count"] == 0
    assert result["skipped_count"] == 1
    assert result["skipped_items"] == [{"id": work_order.id, "reason": "wechat_disabled"}]
    refreshed = client.get("/api/work-orders").json()[0]
    assert refreshed["reminder_count"] == 0
    assert refreshed["last_reminded_at"] is None
    assert refreshed["is_overdue"] is True
    assert not any(
        item["type"] == "reminder" and item.get("operator_name") == "system:auto-reminder"
        for item in refreshed["timeline"]
    )


def test_failed_manual_reminder_does_not_count_as_delivered(work_order_client):
    client, elevator_service, _ = work_order_client
    elevator_service.work_order_service.config.wechat_enabled = False
    elevator = elevator_service.create_elevator(
        name="手动催办微信关闭电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-manual-remind-wechat-disabled",
        location="C1-manual-disabled",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "手动催办关闭接收人",
            "phone": "13600003337",
            "wechat_openid": "openid-manual-remind-disabled",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders()[0]
    work_order.updated_at = work_order.updated_at.replace(year=work_order.updated_at.year - 1)
    elevator_service.work_order_service.work_order_repository.save(work_order)

    remind_response = client.post(
        f"/api/work-orders/{work_order.id}/remind",
        json={"note": "微信关闭时不应计为已提醒", "operator_name": "dispatcher"},
    )

    assert remind_response.status_code == 200
    payload = remind_response.json()
    assert payload["message_status"] == "failed"
    assert payload["message_error"] == "wechat_disabled"
    assert payload["reminder_count"] == 0
    assert payload["last_reminded_at"] is None
    assert payload["is_overdue"] is True
    reminder_events = [item for item in payload["timeline"] if item["type"] == "reminder"]
    assert reminder_events[-1]["success"] is False
    assert reminder_events[-1]["message_error"] == "wechat_disabled"


def test_work_order_service_skips_automatic_overdue_reminders_when_disabled(work_order_client, monkeypatch):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="禁用自动催办电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-auto-remind-disabled",
        location="C2",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "自动催办接收人",
            "phone": "13600003334",
            "wechat_openid": "openid-auto-remind-2",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": f"auto-remind-disabled-{work_order.id}",
        },
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders()[0]
    work_order.updated_at = work_order.updated_at.replace(year=work_order.updated_at.year - 1)
    elevator_service.work_order_service.work_order_repository.save(work_order)
    elevator_service.work_order_service.config.work_order_auto_reminder_enabled = False

    result = elevator_service.work_order_service.run_overdue_reminders()

    assert result["processed_count"] == 0
    refreshed = client.get("/api/work-orders").json()[0]
    assert refreshed["reminder_count"] == 0
    assert refreshed["is_overdue"] is True


def test_work_order_service_respects_automatic_reminder_quiet_hours(work_order_client, monkeypatch):
    client, elevator_service, _ = work_order_client
    elevator = elevator_service.create_elevator(
        name="静默时段自动催办电梯",
        rtsp_url="rtsp://127.0.0.1:8554/work-order-auto-remind-quiet",
        location="C3",
    )
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "静默时段接收人",
            "phone": "13600003335",
            "wechat_openid": "openid-auto-remind-3",
        },
    ).json()
    client.put(
        f"/api/elevators/{elevator.id}",
        json={"assignee_id": assignee["id"]},
    )

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_work_order_notification",
        lambda work_order: {
            "success": True,
            "message_status": "success",
            "message_error": "",
            "message_id": f"auto-remind-quiet-{work_order.id}",
        },
    )

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    work_order = elevator_service.work_order_service.get_work_orders()[0]
    work_order.updated_at = work_order.updated_at.replace(year=work_order.updated_at.year - 1)
    elevator_service.work_order_service.work_order_repository.save(work_order)

    now = datetime.now()
    elevator_service.work_order_service.config.work_order_auto_reminder_enabled = True
    elevator_service.work_order_service.config.work_order_auto_reminder_quiet_hours_start = now.strftime("%H:%M")
    elevator_service.work_order_service.config.work_order_auto_reminder_quiet_hours_end = (
        now + timedelta(minutes=1)
    ).strftime("%H:%M")

    result = elevator_service.work_order_service.run_overdue_reminders()

    assert result["processed_count"] == 0
    refreshed = client.get("/api/work-orders").json()[0]
    assert refreshed["reminder_count"] == 0
    assert refreshed["is_overdue"] is True
def test_work_order_blocked_when_assignee_missing(work_order_client):
    """测试当责任人缺失时，工单状态应为 BLOCKED"""
    client, elevator_service, _ = work_order_client
    
    # 创建一个没有责任人的电梯
    elevator = elevator_service.create_elevator(
        name="无责任人电梯",
        rtsp_url="rtsp://127.0.0.1:8554/no-assignee",
        location="C4",
    )
    
    # 触发报警
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    
    # 获取工单
    work_orders = client.get("/api/work-orders").json()
    assert len(work_orders) == 1
    
    work_order = work_orders[0]
    
    # 验证工单状态为 blocked
    assert work_order["status"] == "blocked"
    assert work_order["message_status"] == "pending"
    assert work_order["message_error"] == "missing_assignee"
    assert work_order["assignee_id"] == ""
    assert work_order["assignee_name"] == ""


def test_work_order_unblocked_when_assignee_assigned(work_order_client):
    """测试当责任人被分配时，工单状态应从 BLOCKED 转换为 PENDING 或 NOTIFIED"""
    client, elevator_service, _ = work_order_client
    
    # 创建一个没有责任人的电梯
    elevator = elevator_service.create_elevator(
        name="待分配责任人电梯",
        rtsp_url="rtsp://127.0.0.1:8554/assign-later",
        location="C5",
    )
    
    # 触发报警
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    
    # 获取工单
    work_orders = client.get("/api/work-orders").json()
    assert len(work_orders) == 1
    work_order = work_orders[0]
    assert work_order["status"] == "blocked"
    
    # 创建一个责任人
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "新责任人",
            "phone": "13600003336",
            "wechat_openid": "openid-new-assignee",
        },
    ).json()
    
    # 分配责任人（带通知）
    response = client.post(
        f"/api/work-orders/{work_order['id']}/assign",
        json={
            "assignee_id": assignee["id"],
            "notify": True,
            "note": "分配责任人",
        },
    )
    assert response.status_code == 200
    
    # 验证工单状态变为 notified
    updated_work_order = response.json()
    assert updated_work_order["status"] == "notified"
    assert updated_work_order["assignee_id"] == assignee["id"]
    assert updated_work_order["assignee_name"] == assignee["name"]
    assert updated_work_order["message_error"] != "missing_assignee"


def test_work_order_unblocked_without_notification(work_order_client):
    """测试当责任人被分配但不通知时，工单状态应从 BLOCKED 转换为 PENDING"""
    client, elevator_service, _ = work_order_client
    
    # 创建一个没有责任人的电梯
    elevator = elevator_service.create_elevator(
        name="待分配责任人电梯-无通知",
        rtsp_url="rtsp://127.0.0.1:8554/assign-later-no-notify",
        location="C6",
    )
    
    # 触发报警
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    
    # 获取工单
    work_orders = client.get("/api/work-orders").json()
    assert len(work_orders) == 1
    work_order = work_orders[0]
    assert work_order["status"] == "blocked"
    
    # 创建一个责任人
    assignee = client.post(
        "/api/assignees",
        json={
            "name": "新责任人-无通知",
            "phone": "13600003337",
            "wechat_openid": "openid-new-assignee-no-notify",
        },
    ).json()
    
    # 分配责任人（不通知）
    response = client.post(
        f"/api/work-orders/{work_order['id']}/assign",
        json={
            "assignee_id": assignee["id"],
            "notify": False,
            "note": "分配责任人但不通知",
        },
    )
    assert response.status_code == 200
    
    # 验证工单状态变为 pending
    updated_work_order = response.json()
    assert updated_work_order["status"] == "pending"
    assert updated_work_order["assignee_id"] == assignee["id"]
    assert updated_work_order["assignee_name"] == assignee["name"]
    assert updated_work_order["message_error"] != "missing_assignee"

