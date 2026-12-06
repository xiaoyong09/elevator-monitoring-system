from types import SimpleNamespace
from pathlib import Path
import sys
import time

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.api.alarms import get_alarm_service
from backend.api.assignees import set_assignee_db
from backend.api.config import set_config
from backend.api.elevators import router as elevators_router, set_elevator_service
from backend.api.wechat import router as wechat_router
import backend.main as main_module
from backend.models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType
from backend.runtime_context import RuntimeContext, bind_runtime


def make_runtime(**overrides):
    defaults = {
        "system_config": SimpleNamespace(host="0.0.0.0"),
        "db_service": object(),
        "alarm_service": object(),
        "voice_service": object(),
        "elevator_service": object(),
        "runtime_root": None,
        "resource_root": None,
        "config_path": None,
        "frontend_dist": None,
    }
    defaults.update(overrides)
    return RuntimeContext(**defaults)


def test_bind_runtime_stores_context_on_app_state():
    app = FastAPI()
    runtime = make_runtime()

    bind_runtime(app, runtime)

    assert app.state.runtime is runtime


def test_alarm_dependency_reads_service_from_app_state():
    app = FastAPI()
    alarm_service = object()
    bind_runtime(app, make_runtime(alarm_service=alarm_service))

    @app.get("/dep")
    def dep_endpoint(service=Depends(get_alarm_service)):
        return {"same": service is alarm_service}

    client = TestClient(app)

    response = client.get("/dep")

    assert response.status_code == 200
    assert response.json() == {"same": True}


def test_elevator_router_reads_service_from_app_state_without_module_singleton():
    class EmptyElevatorService:
        def get_all_elevators(self):
            return []

    set_elevator_service(None)
    app = FastAPI()
    app.include_router(elevators_router)
    bind_runtime(app, make_runtime(elevator_service=EmptyElevatorService()))

    client = TestClient(app)

    response = client.get("/api/elevators")

    assert response.status_code == 200
    assert response.json() == []


def test_wechat_router_reads_config_and_db_from_app_state_without_module_singletons():
    class AssigneeDb:
        def get_assignees(self, active_only=False):
            return [SimpleNamespace(wechat_openid="openid-1")]

    set_config(None)
    set_assignee_db(None)
    app = FastAPI()
    app.include_router(wechat_router)
    bind_runtime(
        app,
        make_runtime(
            system_config=SimpleNamespace(
                wechat_enabled=False,
                wechat_app_id="",
                wechat_app_secret="",
                wechat_template_id_trap="",
                wechat_template_id_door_block="",
                wechat_validation_status="never",
                wechat_validation_error="",
                wechat_validated_at="",
            ),
            db_service=AssigneeDb(),
        ),
    )

    client = TestClient(app)

    response = client.get("/api/wechat/status")

    assert response.status_code == 200
    assert response.json()["openid_ready_count"] == 1


def test_app_lifespan_starts_work_order_auto_reminder_loop(monkeypatch, tmp_path):
    import threading
    started = threading.Event()
    release = threading.Event()
    reminder_counter = {"value": 0}
    had_runtime = hasattr(main_module.app.state, "runtime")
    previous_runtime = getattr(main_module.app.state, "runtime", None)
    fake_config = SimpleNamespace(
        host="127.0.0.1",
        port=8000,
        db_path=str(tmp_path / "lifespan-work-order.db"),
        enable_voice=False,
        tts_enabled=False,
        tts_engine="pyttsx3",
        voice_volume=0.0,
        work_order_auto_reminder_interval_seconds=1,
    )

    class FakeSystemConfig:
        @classmethod
        def load(cls, _path):
            return fake_config

    class FakeDatabaseService:
        def __init__(self, db_path):
            self.db_path = db_path

    class FakeAlarmService:
        def __init__(self, db_service):
            self.db_service = db_service

        def start(self):
            return None

        def stop(self):
            return None

        def subscribe(self, _event, _callback):
            return None

    class FakeVoiceService:
        def __init__(self, enabled, engine, **_kwargs):
            self.enabled = enabled
            self.engine = engine
            self.volume = 0.0

        def set_volume(self, volume):
            self.volume = volume

        def start(self):
            return None

        def stop(self):
            return None

    class FakeWorkOrderService:
        def run_overdue_reminders(self):
            reminder_counter["value"] += 1
            started.set()
            release.wait(timeout=5)
            return {
                "processed_count": 0,
                "processed_ids": [],
                "failed_count": 0,
                "failed_items": [],
            }

    class FakeElevatorService:
        def __init__(self, db_service, alarm_service, system_config=None):
            self.db_service = db_service
            self.alarm_service = alarm_service
            self.system_config = system_config
            self.work_order_service = FakeWorkOrderService()

        def register_callback(self, _event, _callback):
            return None

        def get_all_elevators(self):
            return []

        def shutdown(self):
            return None

        def get_elevator(self, _elevator_id):
            return None

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    monkeypatch.setattr(main_module, "SystemConfig", FakeSystemConfig)
    monkeypatch.setattr(main_module, "DatabaseService", FakeDatabaseService)
    monkeypatch.setattr(main_module, "AlarmService", FakeAlarmService)
    monkeypatch.setattr(main_module, "VoiceService", FakeVoiceService)
    monkeypatch.setattr(main_module, "ElevatorService", FakeElevatorService)

    try:
        with TestClient(main_module.app) as client:
            assert started.wait(2)
            try:
                started_at = time.monotonic()
                assert client.get("/health").status_code == 200
                assert time.monotonic() - started_at < 1
                with client.websocket_connect("/ws/alarms") as socket:
                    socket.send_text("ping")
                    assert socket.receive_text() == "pong"
            finally:
                release.set()
        assert reminder_counter["value"] >= 1
    finally:
        release.set()
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        if had_runtime:
            main_module.app.state.runtime = previous_runtime
        elif hasattr(main_module.app.state, "runtime"):
            delattr(main_module.app.state, "runtime")
        main_module.bind_fallback_runtime(previous_runtime if had_runtime else None)


def test_app_lifespan_routes_tip_notification_to_voice_service(monkeypatch, tmp_path):
    had_runtime = hasattr(main_module.app.state, "runtime")
    previous_runtime = getattr(main_module.app.state, "runtime", None)
    fake_config = SimpleNamespace(
        host="127.0.0.1",
        port=8000,
        db_path=str(tmp_path / "lifespan-tip.db"),
        enable_voice=True,
        tts_enabled=True,
        tts_engine="pyttsx3",
        voice_volume=0.5,
        work_order_auto_reminder_interval_seconds=60,
    )
    expected_elevator = SimpleNamespace(id="elevator-tip-1", name="Tip Elevator")

    class FakeSystemConfig:
        @classmethod
        def load(cls, _path):
            return fake_config

    class FakeDatabaseService:
        def __init__(self, db_path):
            self.db_path = db_path

    class FakeAlarmService:
        def __init__(self, db_service):
            self.db_service = db_service

        def start(self):
            return None

        def stop(self):
            return None

        def subscribe(self, _event, _callback):
            return None

    class FakeVoiceService:
        def __init__(self, enabled, engine, **_kwargs):
            self.enabled = enabled
            self.engine = engine
            self.volume = 0.0
            self.tip_calls = []

        def set_volume(self, volume):
            self.volume = volume

        def start(self):
            return None

        def stop(self):
            return None

        def play_preset_result(self, preset_key, elevator=None, allow_local_fallback=False):
            self.tip_calls.append(
                {
                    "preset_key": preset_key,
                    "elevator": elevator,
                    "allow_local_fallback": allow_local_fallback,
                }
            )
            return {"accepted": True, "preset_key": preset_key}

        def get_dispatcher(self):
            owner = self
            class Dispatcher:
                def submit(self, event, *, elevator, scope):
                    assert event == 'comfort'
                    return owner.play_preset_result('trap_tip', elevator=elevator, allow_local_fallback=False)
            return Dispatcher()

        def speak_trap_alarm(self, elevator=None):
            return True

        def speak_door_block(self, elevator=None):
            return True

    class FakeWorkOrderService:
        def run_overdue_reminders(self):
            return {
                "processed_count": 0,
                "processed_ids": [],
                "failed_count": 0,
                "failed_items": [],
            }

    class FakeElevatorService:
        def __init__(self, db_service, alarm_service, system_config=None):
            self.db_service = db_service
            self.alarm_service = alarm_service
            self.system_config = system_config
            self.work_order_service = FakeWorkOrderService()
            self.callbacks = {}

        def register_callback(self, event, callback):
            self.callbacks[event] = callback

        def get_all_elevators(self):
            return []

        def shutdown(self):
            return None

        def get_elevator(self, elevator_id):
            if elevator_id == expected_elevator.id:
                return expected_elevator
            return None

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    monkeypatch.setattr(main_module, "SystemConfig", FakeSystemConfig)
    monkeypatch.setattr(main_module, "DatabaseService", FakeDatabaseService)
    monkeypatch.setattr(main_module, "AlarmService", FakeAlarmService)
    monkeypatch.setattr(main_module, "VoiceService", FakeVoiceService)
    monkeypatch.setattr(main_module, "ElevatorService", FakeElevatorService)

    try:
        with TestClient(main_module.app):
            runtime = main_module.app.state.runtime
            tip_callback = runtime.elevator_service.callbacks["on_notification"]
            tip_callback(elevator_id=expected_elevator.id, notification_type="tip")
            time.sleep(0.2)

            assert runtime.voice_service.tip_calls == [
                {
                    "preset_key": "trap_tip",
                    "elevator": expected_elevator,
                    "allow_local_fallback": False,
                }
            ]
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        if had_runtime:
            main_module.app.state.runtime = previous_runtime
        elif hasattr(main_module.app.state, "runtime"):
            delattr(main_module.app.state, "runtime")
        main_module.bind_fallback_runtime(previous_runtime if had_runtime else None)


def test_app_lifespan_records_alarm_voice_delivery_result(monkeypatch, tmp_path):
    had_runtime = hasattr(main_module.app.state, "runtime")
    previous_runtime = getattr(main_module.app.state, "runtime", None)
    fake_config = SimpleNamespace(
        host="127.0.0.1",
        port=8000,
        db_path=str(tmp_path / "lifespan-alarm-voice.db"),
        enable_voice=True,
        tts_enabled=True,
        tts_engine="pyttsx3",
        voice_volume=0.5,
        work_order_auto_reminder_interval_seconds=60,
    )
    expected_elevator = SimpleNamespace(id="elevator-alarm-1", name="Alarm Elevator")

    class FakeSystemConfig:
        @classmethod
        def load(cls, _path):
            return fake_config

    class FakeDatabaseService:
        def __init__(self, db_path):
            self.db_path = db_path

    class FakeAlarmRepository:
        def __init__(self):
            self.saved = []

        def save(self, alarm):
            self.saved.append(alarm)
            return True

    class FakeAlarmService:
        def __init__(self, db_service):
            self.db_service = db_service
            self.subscribers = {}
            self.alarm_repository = FakeAlarmRepository()

        def start(self):
            return None

        def stop(self):
            return None

        def subscribe(self, event, callback):
            self.subscribers[event] = callback

    class FakeVoiceService:
        def __init__(self, enabled, engine, **_kwargs):
            self.enabled = enabled
            self.engine = engine
            self.volume = 0.0

        def set_volume(self, volume):
            self.volume = volume

        def start(self):
            return None

        def stop(self):
            return None

        def play_preset_result(self, preset_key, elevator=None, allow_local_fallback=False):
            return {
                "accepted": True,
                "preset_key": preset_key,
                "text": "structured alarm voice",
                "message": "camera_delivered",
                "delivery_target": "camera_speaker",
                "camera_delivery_attempted": True,
                "camera_delivery_status": "delivered",
                "camera_delivery_message": "camera_audio_sent:g711",
                "camera_delivery_backend": "hikvision_isapi_talkback",
                "fallback_used": False,
                "fallback_message": "",
                "allow_local_fallback": allow_local_fallback,
                "elevator_id": getattr(elevator, "id", ""),
            }

        def speak_tip(self, elevator=None):
            return True

        def get_dispatcher(self):
            owner = self
            class Dispatcher:
                def submit(self, event, *, elevator, scope, on_complete):
                    assert event == 'trap_alarm'
                    result = owner.play_preset_result('trap_warning', elevator=elevator, allow_local_fallback=False)
                    on_complete(result)
                    return result
            return Dispatcher()

    class FakeWorkOrderService:
        def run_overdue_reminders(self):
            return {
                "processed_count": 0,
                "processed_ids": [],
                "failed_count": 0,
                "failed_items": [],
            }

    class FakeElevatorService:
        def __init__(self, db_service, alarm_service, system_config=None):
            self.db_service = db_service
            self.alarm_service = alarm_service
            self.system_config = system_config
            self.work_order_service = FakeWorkOrderService()
            self.callbacks = {}

        def register_callback(self, event, callback):
            self.callbacks[event] = callback

        def get_all_elevators(self):
            return []

        def shutdown(self):
            return None

        def get_elevator(self, elevator_id):
            if elevator_id == expected_elevator.id:
                return expected_elevator
            return None

    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    monkeypatch.setattr(main_module, "SystemConfig", FakeSystemConfig)
    monkeypatch.setattr(main_module, "DatabaseService", FakeDatabaseService)
    monkeypatch.setattr(main_module, "AlarmService", FakeAlarmService)
    monkeypatch.setattr(main_module, "VoiceService", FakeVoiceService)
    monkeypatch.setattr(main_module, "ElevatorService", FakeElevatorService)

    try:
        with TestClient(main_module.app):
            runtime = main_module.app.state.runtime
            created_callback = runtime.alarm_service.subscribers["created"]
            alarm = Alarm(
                id="trap_elevator-alarm-1_1",
                elevator_id=expected_elevator.id,
                elevator_name=expected_elevator.name,
                alarm_type=AlarmType.TRAP,
                level=AlarmLevel.EMERGENCY,
                status=AlarmStatus.PENDING,
                description="alarm voice persistence",
                location="lobby",
            )
            created_callback(SimpleNamespace(alarm=alarm, event_type="created"))
            time.sleep(0.2)

            voice_delivery = alarm.extra_data["voice_delivery"]
            assert voice_delivery["delivery_target"] == "camera_speaker"
            assert voice_delivery["camera_delivery_backend"] == "hikvision_isapi_talkback"
            assert voice_delivery["preset_key"] == "trap_warning"
            assert voice_delivery["allow_local_fallback"] is False
            assert runtime.alarm_service.alarm_repository.saved[-1] is alarm
    finally:
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        if had_runtime:
            main_module.app.state.runtime = previous_runtime
        elif hasattr(main_module.app.state, "runtime"):
            delattr(main_module.app.state, "runtime")
        main_module.bind_fallback_runtime(previous_runtime if had_runtime else None)
