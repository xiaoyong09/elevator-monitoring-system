import shutil
import sys
import uuid
from pathlib import Path
import json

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


@pytest.fixture
def wechat_client():
    temp_dir = make_test_dir("wechat-guidance")
    db_path = temp_dir / "wechat-guidance.db"

    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        wechat_enabled=False,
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
        yield client, elevator_service, system_config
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


def test_wechat_status_reports_missing_required_fields(wechat_client):
    client, _, _ = wechat_client

    response = client.get("/api/wechat/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is False
    assert "wechat_app_id" in payload["missing_fields"]
    assert payload["validation_status"] == "never"
    assert payload["assignee_count"] == 0
    assert payload["openid_ready_count"] == 0
    assert payload["openid_missing_count"] == 0
    assert payload["openid_missing_assignees"] == []


def test_wechat_status_reports_configured_but_unvalidated(wechat_client):
    client, _, system_config = wechat_client
    system_config.wechat_enabled = True
    system_config.wechat_app_id = "wx-app"
    system_config.wechat_app_secret = "wx-secret"
    system_config.wechat_template_id_trap = "tpl-trap"
    system_config.wechat_template_id_door_block = "tpl-door"

    response = client.get("/api/wechat/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["validation_status"] == "never"


def test_wechat_status_reports_openid_missing_assignees(wechat_client):
    client, _, system_config = wechat_client
    system_config.wechat_enabled = True
    system_config.wechat_app_id = "wx-app"
    system_config.wechat_app_secret = "wx-secret"
    system_config.wechat_template_id_trap = "tpl-trap"
    system_config.wechat_template_id_door_block = "tpl-door"
    ready_assignee = client.post(
        "/api/assignees",
        json={
            "name": "已就绪责任人",
            "phone": "13800138010",
            "wechat_openid": "openid-ready",
        },
    ).json()
    missing_assignee = client.post(
        "/api/assignees",
        json={
            "name": "待补责任人",
            "phone": "13800138011",
            "wechat_openid": "",
        },
    ).json()

    response = client.get("/api/wechat/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["assignee_count"] == 2
    assert payload["openid_ready_count"] == 1
    assert payload["openid_missing_count"] == 1
    assert payload["openid_missing_assignees"] == [
        {
            "id": missing_assignee["id"],
            "name": "待补责任人",
            "phone": "13800138011",
        }
    ]
    assert ready_assignee["id"] not in {item["id"] for item in payload["openid_missing_assignees"]}


def test_wechat_test_message_fails_without_openid_ready_assignee(wechat_client):
    client, _, system_config = wechat_client
    system_config.wechat_enabled = True
    system_config.wechat_app_id = "wx-app"
    system_config.wechat_app_secret = "wx-secret"
    system_config.wechat_template_id_trap = "tpl-trap"
    system_config.wechat_template_id_door_block = "tpl-door"

    response = client.post("/api/wechat/test-message", json={"assignee_id": "missing"})

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "openid_not_ready"


def test_wechat_test_message_records_successful_validation(wechat_client, monkeypatch):
    client, elevator_service, system_config = wechat_client
    system_config.wechat_enabled = True
    system_config.wechat_app_id = "wx-app"
    system_config.wechat_app_secret = "wx-secret"
    system_config.wechat_template_id_trap = "tpl-trap"
    system_config.wechat_template_id_door_block = "tpl-door"

    assignee = client.post(
        "/api/assignees",
        json={
            "name": "测试责任人",
            "phone": "13800138000",
            "wechat_openid": "openid-test",
        },
    ).json()

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_test_message",
        lambda assignee: {
            "success": True,
            "message_error": "",
            "message_id": "wechat-test-1",
        },
    )

    response = client.post("/api/wechat/test-message", json={"assignee_id": assignee["id"]})

    assert response.status_code == 200
    assert system_config.wechat_validation_status == "success"


def test_wechat_test_message_persists_validation_state(wechat_client, monkeypatch):
    client, elevator_service, system_config = wechat_client
    system_config.wechat_enabled = True
    system_config.wechat_app_id = "wx-app"
    system_config.wechat_app_secret = "wx-secret"
    system_config.wechat_template_id_trap = "tpl-trap"
    system_config.wechat_template_id_door_block = "tpl-door"
    runtime_config_path = Path.cwd() / "build" / "pytest-temp" / f"wechat-config-{uuid.uuid4().hex}.json"
    monkeypatch.setenv("ELEVATOR_MONITOR_CONFIG_PATH", str(runtime_config_path))

    assignee = client.post(
        "/api/assignees",
        json={
            "name": "持久化测试",
            "phone": "13800138001",
            "wechat_openid": "openid-persist",
        },
    ).json()

    monkeypatch.setattr(
        elevator_service.work_order_service.wechat_push_service,
        "send_test_message",
        lambda assignee: {
            "success": True,
            "message_error": "",
            "message_id": "wechat-test-persist",
        },
    )

    try:
        response = client.post("/api/wechat/test-message", json={"assignee_id": assignee["id"]})

        assert response.status_code == 200
        assert runtime_config_path.exists() is True

        saved = json.loads(runtime_config_path.read_text(encoding="utf-8"))
        assert saved["wechat_validation_status"] == "success"
        assert saved["wechat_validation_error"] == ""
        assert saved["wechat_validated_at"] != ""
    finally:
        runtime_config_path.unlink(missing_ok=True)


def test_wechat_test_message_does_not_persist_into_repository_config(wechat_client):
    client, _, system_config = wechat_client
    repository_config_path = ROOT / "config" / "system.json"
    before = repository_config_path.read_text(encoding="utf-8")

    system_config.wechat_enabled = True
    system_config.wechat_app_id = "wx-app"
    system_config.wechat_app_secret = "wx-secret"
    system_config.wechat_template_id_trap = "tpl-trap"
    system_config.wechat_template_id_door_block = "tpl-door"

    assignee = client.post(
        "/api/assignees",
        json={
            "name": "仓库配置隔离测试",
            "phone": "13800138002",
            "wechat_openid": "",
        },
    ).json()

    response = client.post("/api/wechat/test-message", json={"assignee_id": assignee["id"]})

    assert response.status_code == 400
    assert repository_config_path.read_text(encoding="utf-8") == before
