import shutil
import sys
import uuid
from pathlib import Path

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.api.elevators import generate_mjpeg_stream  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.models.elevator import ROIPosition  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402
import backend.services.elevator_service as elevator_service_module  # noqa: E402


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def diagnostics_client():
    temp_dir = make_test_dir("monitor-diag")
    db_path = temp_dir / "diagnostics.db"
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

    client = TestClient(main_module.app)

    try:
        yield client, elevator_service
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


def test_diagnostics_endpoint_reports_monitor_not_started(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/diag",
        location="Diag Lobby",
    )

    response = client.get(f"/api/elevators/{elevator.id}/diagnostics")

    assert response.status_code == 200
    payload = response.json()
    assert payload["elevator_exists"] is True
    assert payload["monitor_present"] is False
    assert payload["latest_frame_available"] is False
    assert payload["stream_state"] == "disconnected"
    assert payload["reconnect_attempts"] == 0
    assert payload["last_frame_age_seconds"] is None
    assert payload["summary"] == "监控尚未启动"
    assert "先在详情页启动监控" in payload["suggested_actions"]


def test_diagnostics_endpoint_includes_rust_engine_self_check(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Rust Diag Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/rust-diag",
        location="Diag Lobby",
    )

    class FakeRustMonitorEngine:
        def self_check(self):
            return {
                "available": True,
                "health_label": "就绪",
                "summary": "Rust 监控引擎自检通过",
                "snapshot": {
                    "engine_name": "Rust 监控引擎",
                    "status": "ready",
                    "channel_count": 0,
                    "running_count": 0,
                    "channels": [],
                },
            }

    elevator_service.rust_monitor_engine = FakeRustMonitorEngine()

    response = client.get(f"/api/elevators/{elevator.id}/diagnostics")

    assert response.status_code == 200
    payload = response.json()
    assert payload["rust_engine"]["available"] is True
    assert payload["rust_engine"]["health_label"] == "就绪"
    assert payload["rust_engine"]["summary"] == "Rust 监控引擎自检通过"


def test_snapshot_and_calibrate_errors_include_diagnostics(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator 2",
        rtsp_url="rtsp://127.0.0.1:8554/diag-2",
        location="Diag Lobby",
    )

    snapshot_response = client.get(f"/api/elevators/{elevator.id}/snapshot")
    assert snapshot_response.status_code == 404
    snapshot_detail = snapshot_response.json()["detail"]
    assert snapshot_detail["code"] == "monitor_not_started"
    assert snapshot_detail["diagnostics"]["monitor_present"] is False
    assert snapshot_detail["diagnostics"]["summary"] == "监控尚未启动"

    calibrate_response = client.post(f"/api/elevators/{elevator.id}/calibrate")
    assert calibrate_response.status_code == 400
    calibrate_detail = calibrate_response.json()["detail"]
    assert calibrate_detail["code"] == "monitor_not_started"
    assert calibrate_detail["diagnostics"]["elevator_exists"] is True
    assert "检查 RTSP 地址是否已保存" in calibrate_detail["diagnostics"]["suggested_actions"]


def test_diagnostics_endpoint_reports_rtsp_connection_guidance(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator 4",
        rtsp_url="rtsp://127.0.0.1:8554/diag-4",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def is_running(self):
            return False

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "elevator_name": elevator.name,
                "rtsp_url": elevator.rtsp_url,
                "is_connected": False,
                "is_running": False,
                "latest_frame_available": False,
                "last_frame_at": None,
                "last_error": "rtsp_connect_failed",
                "read_failures": 0,
                "fps": 0,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/diagnostics")

    assert response.status_code == 200
    payload = response.json()
    assert payload["summary"] == "RTSP 连接失败"
    assert "确认 RTSP 地址、账号密码和通道号是否正确" in payload["suggested_actions"]
    assert "确认现场网络、防火墙或交换机策略允许访问摄像头" in payload["suggested_actions"]


def test_diagnostics_endpoint_flags_vendor_cloud_urls_as_not_directly_supported(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Ezviz Cloud Elevator",
        rtsp_url="ezopen://open.ys7.com/ABCDEF123456/1.live",
        location="North Lobby",
        camera_vendor="ezviz",
        camera_model="CS-H4-V201-1H3WKFL",
    )

    class FakeMonitor:
        def is_running(self):
            return False

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "elevator_name": elevator.name,
                "rtsp_url": elevator.rtsp_url,
                "is_connected": False,
                "is_running": False,
                "latest_frame_available": False,
                "last_frame_at": None,
                "last_error": "rtsp_connect_failed",
                "read_failures": 0,
                "fps": 0,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/diagnostics")

    assert response.status_code == 200
    payload = response.json()
    assert payload["stream_url_scheme"] == "ezopen"
    assert payload["stream_url_kind"] == "vendor_cloud"
    assert payload["stream_vendor_hint"] == "ezviz"
    assert payload["stream_runtime_support"] is False
    assert payload["stream_self_check_summary"] == "当前地址不是系统可直连的视频流"
    assert payload["summary"] == "当前地址不是系统可直连的视频流"
    assert any("ezopen://" in item for item in payload["suggested_actions"])
    assert any("rtsp://" in item for item in payload["suggested_actions"])


def test_start_monitor_failure_includes_diagnostics(diagnostics_client, monkeypatch):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator 3",
        rtsp_url="rtsp://127.0.0.1:8554/diag-3",
        location="Diag Lobby",
    )

    monkeypatch.setattr(elevator_service, "start_monitor", lambda elevator_id: False)
    monkeypatch.setattr(
        elevator_service,
        "get_monitor_diagnostics",
        lambda elevator_id: {
            "elevator_exists": True,
            "monitor_present": False,
            "is_running": False,
            "last_error": "rtsp_connect_failed",
            "rtsp_url": elevator.rtsp_url,
            "latest_frame_available": False,
        },
    )

    response = client.post(f"/api/elevators/{elevator.id}/start")

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "monitor_start_failed"
    assert detail["diagnostics"]["last_error"] == "rtsp_connect_failed"
    assert "视频流" in detail["message"]
    assert "RTSP 地址" not in detail["message"]


def test_start_monitor_real_connect_failure_preserves_cached_diagnostics(diagnostics_client, monkeypatch):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Cached Failure Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/cached-failure",
        location="Diag Lobby",
    )

    class FakeFailingMonitor:
        def __init__(self, config):
            self.config = config

        def set_door_roi(self, *_args):
            return None

        def add_mask_roi(self, *_args):
            return None

        def set_detection_roi(self, *_args):
            return None

        def set_floor_display_roi(self, *_args):
            return None

        def register_callback(self, *_args):
            return None

        def connect(self):
            return False

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "is_running": False,
                "latest_frame_available": False,
                "last_error": "rtsp_connect_failed",
                "read_failures": 0,
                "fps": 0,
                "stream_state": "error",
                "first_frame_received": False,
                "reconnect_attempts": 0,
                "effective_online": False,
            }

    monkeypatch.setattr(elevator_service_module, "ElevatorMonitor", FakeFailingMonitor)

    response = client.post(f"/api/elevators/{elevator.id}/start")

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "monitor_start_failed"
    assert detail["diagnostics"]["monitor_present"] is False
    assert detail["diagnostics"]["last_error"] == "rtsp_connect_failed"
    assert detail["diagnostics"]["stream_state"] == "start_failed"
    assert detail["message"]


def test_start_monitor_real_connect_failure_disconnects_failed_monitor(diagnostics_client, monkeypatch):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Cleanup Failure Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/cleanup-failure",
        location="Diag Lobby",
    )

    class FakeFailingMonitor:
        instances = []

        def __init__(self, config):
            self.config = config
            self.disconnect_called = False
            FakeFailingMonitor.instances.append(self)

        def set_door_roi(self, *_args):
            return None

        def add_mask_roi(self, *_args):
            return None

        def set_detection_roi(self, *_args):
            return None

        def set_floor_display_roi(self, *_args):
            return None

        def register_callback(self, *_args):
            return None

        def connect(self):
            return False

        def disconnect(self):
            self.disconnect_called = True

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "is_running": False,
                "latest_frame_available": False,
                "last_error": "rtsp_connect_failed",
                "read_failures": 0,
                "fps": 0,
                "stream_state": "error",
                "first_frame_received": False,
                "reconnect_attempts": 0,
                "effective_online": False,
            }

    monkeypatch.setattr(elevator_service_module, "ElevatorMonitor", FakeFailingMonitor)

    response = client.post(f"/api/elevators/{elevator.id}/start")

    assert response.status_code == 400
    assert len(FakeFailingMonitor.instances) == 1
    assert FakeFailingMonitor.instances[0].disconnect_called is True
    assert elevator.id not in elevator_service._monitors


def test_start_monitor_failure_message_reports_direct_stream_issue(diagnostics_client, monkeypatch):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Ezviz Start Failure",
        rtsp_url="ezopen://open.ys7.com/ABCDEF123456/1.live",
        location="North Lobby",
        camera_vendor="ezviz",
        camera_model="CS-H4-V201-1H3WKFL",
    )

    monkeypatch.setattr(elevator_service, "start_monitor", lambda elevator_id: False)
    monkeypatch.setattr(
        elevator_service,
        "get_monitor_diagnostics",
        lambda elevator_id: {
            "elevator_exists": True,
            "monitor_present": False,
            "is_running": False,
            "last_error": "rtsp_connect_failed",
            "rtsp_url": elevator.rtsp_url,
            "stream_url_scheme": "ezopen",
            "stream_url_kind": "vendor_cloud",
            "stream_runtime_support": False,
            "summary": "当前地址不是系统可直连的视频流",
            "latest_frame_available": False,
        },
    )

    response = client.post(f"/api/elevators/{elevator.id}/start")

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "monitor_start_failed"
    assert "当前地址不是系统可直连的视频流" in detail["message"]
    assert "RTSP 地址" not in detail["message"]


def test_calibrate_uses_collected_live_frames(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator 5",
        rtsp_url="rtsp://127.0.0.1:8554/diag-5",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def __init__(self):
            self.config = type(
                "Config",
                (),
                {
                    "suspect_threshold": 180,
                    "tip_notification_time": 60,
                    "door_block_time": 60,
                    "door_stable_time": 3,
                    "door_variance_threshold": 520.0,
                    "flow_threshold": 0.42,
                    "door_consecutive_frames": 5,
                },
            )()
            self.sample_call = None
            self.received_frames = []

        def get_latest_frame(self):
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
            self.sample_call = (duration_seconds, sample_count)
            return [np.full((8, 8, 3), fill_value=index, dtype=np.uint8) for index in range(12)]

        def auto_calibrate(self, frames):
            self.received_frames = frames

    fake_monitor = FakeMonitor()
    elevator_service._monitors[elevator.id] = fake_monitor

    response = client.post(f"/api/elevators/{elevator.id}/calibrate")

    assert response.status_code == 200
    assert fake_monitor.sample_call == (10.0, 30)
    assert len(fake_monitor.received_frames) == 12


def test_calibrate_runtime_failure_returns_structured_diagnostics(diagnostics_client):
    _client, elevator_service = diagnostics_client
    client = TestClient(main_module.app, raise_server_exceptions=False)
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Calibrate Failure",
        rtsp_url="rtsp://127.0.0.1:8554/diag-calibration-failure",
        location="Diag Lobby",
    )

    class FailingMonitor:
        def __init__(self):
            self.config = type(
                "Config",
                (),
                {
                    "suspect_threshold": 180,
                    "tip_notification_time": 60,
                    "door_block_time": 60,
                    "door_stable_time": 3,
                    "door_variance_threshold": 520.0,
                    "flow_threshold": 0.42,
                    "door_consecutive_frames": 5,
                },
            )()

        def is_running(self):
            return True

        def get_latest_frame(self):
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
            return [np.full((8, 8, 3), fill_value=index, dtype=np.uint8) for index in range(12)]

        def auto_calibrate(self, frames):
            raise RuntimeError("opencv calibration failed")

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "is_running": True,
                "is_connected": True,
                "latest_frame_available": True,
                "last_error": None,
                "stream_state": "streaming",
            }

    elevator_service._monitors[elevator.id] = FailingMonitor()

    response = client.post(f"/api/elevators/{elevator.id}/calibrate")

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/json")
    detail = response.json()["detail"]
    assert detail["code"] == "calibration_runtime_error"
    assert detail["message"] == "自动校准执行异常，请导出诊断并检查后端日志"
    assert detail["diagnostics"]["latest_frame_available"] is True


def test_calibrate_persists_last_calibration_metadata(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Calibrated",
        rtsp_url="rtsp://127.0.0.1:8554/diag-calibrated",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def __init__(self):
            self.config = type(
                "Config",
                (),
                {
                    "suspect_threshold": 180,
                    "tip_notification_time": 60,
                    "door_block_time": 60,
                    "door_stable_time": 3,
                    "door_variance_threshold": 520.0,
                    "flow_threshold": 0.42,
                    "door_consecutive_frames": 5,
                },
            )()

        def is_running(self):
            return False

        def get_latest_frame(self):
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
            return [np.full((8, 8, 3), fill_value=index, dtype=np.uint8) for index in range(12)]

        def auto_calibrate(self, frames):
            self.config.door_variance_threshold = 760.0
            self.config.flow_threshold = 0.58

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.post(f"/api/elevators/{elevator.id}/calibrate")

    assert response.status_code == 200
    payload = response.json()
    assert payload["config"]["flow_threshold"] == 0.58
    assert payload["last_calibration"]["sample_count"] == 12
    assert payload["last_calibration"]["sample_target"] == 30
    assert payload["last_calibration"]["duration_seconds"] == 10.0
    assert payload["last_calibration"]["previous_config"]["flow_threshold"] == 0.42
    assert payload["last_calibration"]["config"]["flow_threshold"] == 0.58
    assert payload["last_calibration"]["completed_at"]

    persisted = elevator_service.db.get_elevator(elevator.id)
    assert persisted is not None
    assert persisted.last_calibration is not None
    assert persisted.last_calibration.previous_config.flow_threshold == 0.42
    assert persisted.last_calibration.config.flow_threshold == 0.58

    get_response = client.get(f"/api/elevators/{elevator.id}")
    assert get_response.status_code == 200
    fetched = get_response.json()
    assert fetched["last_calibration"]["config"]["door_variance_threshold"] == 760.0
    assert fetched["last_calibration"]["previous_config"]["door_variance_threshold"] == 520.0


def test_calibrate_persists_door_baseline_reference_metadata(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Baseline",
        rtsp_url="rtsp://127.0.0.1:8554/diag-baseline",
        location="Diag Lobby",
    )
    elevator.rois = [
        ROIPosition(x=10, y=12, width=24, height=36, type="door", name="门缝检测区"),
    ]
    elevator_service.update_elevator(elevator)

    class FakeMonitor:
        def __init__(self):
            self.config = type(
                "Config",
                (),
                {
                    "suspect_threshold": 180,
                    "tip_notification_time": 60,
                    "door_block_time": 60,
                    "door_stable_time": 4,
                    "door_variance_threshold": 680.0,
                    "flow_threshold": 0.42,
                    "door_consecutive_frames": 5,
                },
            )()

        def is_running(self):
            return False

        def get_latest_frame(self):
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
            return [np.full((8, 8, 3), fill_value=index, dtype=np.uint8) for index in range(12)]

        def auto_calibrate(self, frames):
            self.config.door_variance_threshold = 760.0
            self.config.flow_threshold = 0.58

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.post(f"/api/elevators/{elevator.id}/calibrate")

    assert response.status_code == 200
    payload = response.json()["last_calibration"]
    assert payload["door_baseline_required"] is False
    assert payload["door_baseline_status"] == "verified"
    assert payload["door_baseline_verified_at"]
    assert payload["door_baseline_pending_items"] == []
    assert payload["door_baseline_reference_config"]["door_variance_threshold"] == 760.0
    assert payload["door_baseline_reference_roi"]["type"] == "door"
    assert payload["door_baseline_reference_roi"]["width"] == 24


def test_door_baseline_turns_pending_after_door_parameter_change_until_confirmation(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Door Baseline",
        rtsp_url="rtsp://127.0.0.1:8554/diag-door-baseline",
        location="Diag Lobby",
    )
    elevator.rois = [
        ROIPosition(x=20, y=18, width=40, height=48, type="door", name="门缝检测区"),
    ]
    elevator_service.update_elevator(elevator)

    class FakeMonitor:
        def __init__(self):
            self.config = type(
                "Config",
                (),
                {
                    "suspect_threshold": 180,
                    "tip_notification_time": 60,
                    "door_block_time": 60,
                    "door_stable_time": 3,
                    "door_variance_threshold": 640.0,
                    "flow_threshold": 0.42,
                    "door_consecutive_frames": 5,
                },
            )()

        def is_running(self):
            return False

        def get_latest_frame(self):
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
            return [np.full((8, 8, 3), fill_value=index, dtype=np.uint8) for index in range(12)]

        def auto_calibrate(self, frames):
            return None

    elevator_service._monitors[elevator.id] = FakeMonitor()
    calibrate_response = client.post(f"/api/elevators/{elevator.id}/calibrate")
    assert calibrate_response.status_code == 200

    update_response = client.put(
        f"/api/elevators/{elevator.id}",
        json={
            "config": {
                "suspect_threshold": 180,
                "tip_notification_time": 60,
                "door_block_time": 60,
                "door_stable_time": 5,
                "door_variance_threshold": 820.0,
                "flow_threshold": 0.42,
                "consecutive_frames": 5,
            },
            "rois": [
                {
                    "x": 22,
                    "y": 18,
                    "width": 40,
                    "height": 48,
                    "type": "door",
                    "name": "门缝检测区",
                },
            ],
        },
    )

    assert update_response.status_code == 200
    updated_payload = update_response.json()["last_calibration"]
    assert updated_payload["door_baseline_required"] is True
    assert updated_payload["door_baseline_status"] == "pending"
    assert sorted(updated_payload["door_baseline_pending_items"]) == [
        "door_roi",
        "door_stable_time",
        "door_variance_threshold",
    ]

    confirm_response = client.post(
        f"/api/elevators/{elevator.id}/door-baseline/confirm",
        json={"note": "现场补测通过"},
    )

    assert confirm_response.status_code == 200
    confirmed_payload = confirm_response.json()["last_calibration"]
    assert confirmed_payload["door_baseline_required"] is False
    assert confirmed_payload["door_baseline_status"] == "verified"
    assert confirmed_payload["door_baseline_note"] == "现场补测通过"
    assert confirmed_payload["door_baseline_pending_items"] == []
    assert confirmed_payload["door_baseline_reference_config"]["door_variance_threshold"] == 820.0
    assert confirmed_payload["door_baseline_reference_config"]["door_stable_time"] == 5
    assert confirmed_payload["door_baseline_reference_roi"]["x"] == 22

    persisted = elevator_service.db.get_elevator(elevator.id)
    assert persisted is not None
    assert persisted.last_calibration is not None
    assert persisted.last_calibration.door_baseline_required is False
    assert persisted.last_calibration.door_baseline_note == "现场补测通过"


def test_diagnostics_endpoint_reports_frozen_frame_suspicion_guidance(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Frozen",
        rtsp_url="rtsp://127.0.0.1:8554/diag-frozen",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "elevator_name": elevator.name,
                "rtsp_url": elevator.rtsp_url,
                "is_connected": True,
                "is_running": True,
                "latest_frame_available": True,
                "last_frame_at": "2026-04-16T10:00:30",
                "last_frame_age_seconds": 0.2,
                "last_error": None,
                "read_failures": 0,
                "fps": 12,
                "stream_state": "frozen_suspected",
                "effective_online": True,
                "frozen_frame_suspected": True,
                "frame_repeat_count": 180,
                "frame_repeat_seconds": 32.0,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/diagnostics")

    assert response.status_code == 200
    payload = response.json()
    assert payload["stream_state"] == "frozen_suspected"
    assert payload["effective_online"] is True
    assert payload["frozen_frame_suspected"] is True
    assert payload["frame_repeat_seconds"] == 32.0
    assert "卡帧" in payload["summary"]
    assert any("刷新诊断" in action for action in payload["suggested_actions"])


def test_diagnostics_refresh_updates_online_cache_after_startup_warmup(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Warmup",
        rtsp_url="rtsp://127.0.0.1:8554/diag-warmup",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "elevator_name": elevator.name,
                "rtsp_url": elevator.rtsp_url,
                "is_connected": True,
                "is_running": True,
                "latest_frame_available": True,
                "last_frame_at": "2026-04-16T10:00:30",
                "last_frame_age_seconds": 0.2,
                "last_error": None,
                "read_failures": 0,
                "fps": 8,
                "stream_state": "streaming",
                "effective_online": True,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._update_monitor_status_cache(
        elevator.id,
        {
            "is_running": True,
            "effective_online": False,
            "stream_state": "starting",
            "latest_frame_available": False,
            "fps": 0,
        },
    )

    stale_response = client.get(f"/api/elevators/{elevator.id}")
    assert stale_response.status_code == 200
    assert stale_response.json()["is_online"] is False

    diagnostics_response = client.get(f"/api/elevators/{elevator.id}/diagnostics")
    assert diagnostics_response.status_code == 200
    assert diagnostics_response.json()["summary"] == "监控运行正常"

    refreshed_response = client.get(f"/api/elevators/{elevator.id}")
    assert refreshed_response.status_code == 200
    assert refreshed_response.json()["is_online"] is True


def test_diagnostics_endpoint_reports_stale_stream_as_effectively_offline(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Stale",
        rtsp_url="rtsp://127.0.0.1:8554/diag-stale",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            return {
                "elevator_id": elevator.id,
                "elevator_name": elevator.name,
                "rtsp_url": elevator.rtsp_url,
                "is_connected": False,
                "is_running": True,
                "latest_frame_available": False,
                "last_frame_at": "2026-04-16T10:00:00",
                "last_frame_age_seconds": 8.4,
                "last_error": "frame_stale",
                "read_failures": 0,
                "fps": 0,
                "stream_state": "stale",
                "effective_online": False,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/diagnostics")

    assert response.status_code == 200
    payload = response.json()
    assert payload["stream_state"] == "stale"
    assert payload["effective_online"] is False
    assert payload["summary"] == "缓存画面已过期，实时流可能卡住"


def test_snapshot_response_disables_caching(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Snapshot",
        rtsp_url="rtsp://127.0.0.1:8554/diag-snapshot",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((8, 8, 3), fill_value=64, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/snapshot?t=123")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, no-cache, must-revalidate, private"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["expires"] == "0"
    assert response.headers["x-accel-buffering"] == "no"


def test_snapshot_endpoint_can_return_small_dashboard_thumbnail(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Thumbnail",
        rtsp_url="rtsp://127.0.0.1:8554/diag-thumbnail",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((80, 160, 3), fill_value=96, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/snapshot?max_width=40&quality=55")

    assert response.status_code == 200
    decoded = cv2.imdecode(np.frombuffer(response.content, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert decoded.shape[1] == 40
    assert decoded.shape[0] == 20
    assert response.headers["x-snapshot-resized"] == "true"


def test_preview_stream_stops_quietly_when_monitor_frame_lookup_fails():
    class FailingMonitor:
        def is_running(self):
            return True

        def get_latest_frame(self):
            raise RuntimeError("camera stalled")

    stream = generate_mjpeg_stream(FailingMonitor())

    assert list(stream) == []


def test_preview_stream_response_disables_caching(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Preview",
        rtsp_url="rtsp://127.0.0.1:8554/diag-preview",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def __init__(self):
            self.running = True

        def is_running(self):
            return self.running

        def get_latest_frame(self):
            return np.full((8, 8, 3), fill_value=128, dtype=np.uint8)

        def get_diagnostics(self):
            self.running = False
            return {
                "last_frame_at": "2026-04-16T10:00:30",
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/preview.mjpg?t=123")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("multipart/x-mixed-replace")
    assert response.headers["cache-control"] == "no-store, no-cache, must-revalidate, private"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["expires"] == "0"
    assert response.headers["x-accel-buffering"] == "no"


def test_live_preview_reuses_running_monitor_frames(diagnostics_client):
    client, elevator_service = diagnostics_client
    elevator = elevator_service.create_elevator(
        name="Diag Elevator Shared Live",
        rtsp_url="rtsp://127.0.0.1:8554/diag-shared-live",
        location="Diag Lobby",
    )

    class FakeMonitor:
        def __init__(self):
            self.running_checks = 0

        def is_running(self):
            self.running_checks += 1
            return self.running_checks <= 2

        def get_latest_frame(self):
            return np.full((8, 12, 3), fill_value=128, dtype=np.uint8)

        def get_diagnostics(self):
            return {"last_frame_at": "2026-04-16T10:00:30"}

    monitor = FakeMonitor()
    elevator_service._monitors[elevator.id] = monitor

    response = client.get(f"/api/elevators/{elevator.id}/live.mjpg?target_fps=1")

    assert response.status_code == 200
    assert response.headers["x-preview-channel"] == "monitor-shared"
    assert b"--frame" in response.content
