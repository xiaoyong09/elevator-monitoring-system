import sys
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.models.elevator import Elevator  # noqa: E402


def install_runtime(config: SystemConfig, elevator_service=None) -> TestClient:
    main_module.system_config = config
    main_module.elevator_service = elevator_service
    set_config(config)
    set_elevator_service(elevator_service)
    return TestClient(main_module.app)


def restore_runtime(previous):
    main_module.system_config = previous["system_config"]
    main_module.elevator_service = previous["elevator_service"]
    set_config(previous["system_config"])
    set_elevator_service(previous["elevator_service"])


def test_rust_engine_preflight_uses_runtime_adapter():
    previous = {
        "system_config": main_module.system_config,
        "elevator_service": main_module.elevator_service,
    }

    class FakeRustMonitorEngine:
        def self_check(self, force=False, channels=None):
            return {
                "available": True,
                "health_label": "就绪",
                "summary": "Rust 监控引擎自检通过",
                "binary_path": "E:/cargo-targets/elevator-monitor-engine/debug/monitor-engine.exe",
                "snapshot": {
                    "engine_name": "Rust 监控引擎",
                    "status": "ready",
                    "channel_count": 0,
                    "running_count": 0,
                    "channels": [],
                },
                "suggested_actions": [],
            }

    elevator_service = SimpleNamespace(rust_monitor_engine=FakeRustMonitorEngine())
    client = install_runtime(SystemConfig(), elevator_service=elevator_service)

    try:
        response = client.get("/api/config/rust-engine/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert payload["available"] is True
        assert payload["health_label"] == "就绪"
        assert payload["summary"] == "Rust 监控引擎自检通过"
        assert payload["snapshot"]["engine_name"] == "Rust 监控引擎"
    finally:
        restore_runtime(previous)


def test_rust_engine_preflight_reports_unavailable_when_no_runtime(monkeypatch):
    previous = {
        "system_config": main_module.system_config,
        "elevator_service": main_module.elevator_service,
    }

    class FakeAdapter:
        @classmethod
        def from_system_config(cls, config):
            return cls()

        def self_check(self, force=False, channels=None):
            return {
                "available": False,
                "health_label": "未接入",
                "summary": "Rust 监控引擎未找到",
                "snapshot": None,
                "suggested_actions": ["设置 ELEVATOR_MONITOR_RUST_ENGINE 指向 monitor-engine 可执行文件"],
            }

    monkeypatch.setattr("backend.api.config.RustMonitorEngineAdapter", FakeAdapter)
    client = install_runtime(SystemConfig(), elevator_service=None)

    try:
        response = client.get("/api/config/rust-engine/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert payload["available"] is False
        assert payload["health_label"] == "未接入"
        assert payload["summary"] == "Rust 监控引擎未找到"
    finally:
        restore_runtime(previous)


def test_rust_engine_preflight_registers_runtime_elevators_as_engine_channels():
    previous = {
        "system_config": main_module.system_config,
        "elevator_service": main_module.elevator_service,
    }
    captured = {}

    class FakeRustMonitorEngine:
        def self_check(self, force=False, channels=None):
            captured["force"] = force
            captured["channels"] = channels
            return {
                "available": True,
                "health_label": "就绪",
                "summary": "Rust 监控引擎自检通过",
                "snapshot": {
                    "engine_name": "Rust 监控引擎",
                    "status": "ready",
                    "channel_count": len(channels or []),
                    "running_count": 0,
                    "channels": [
                        {
                            "elevator_id": item["elevator_id"],
                            "elevator_name": item["elevator_name"],
                            "state": "registered",
                            "connected": False,
                            "latest_frame_available": False,
                            "frames_processed": 0,
                            "read_failures": 0,
                            "process_interval_ms": item["process_interval_ms"],
                            "frame_skip": item["frame_skip"],
                            "source_mask": "rtsp://***:***@192.168.1.64:554/Streaming/Channels/101",
                        }
                        for item in (channels or [])
                    ],
                },
                "suggested_actions": [],
            }

    elevator_service = SimpleNamespace(
        rust_monitor_engine=FakeRustMonitorEngine(),
        get_all_elevators=lambda: [
            Elevator(
                id="pilot-a",
                name="2栋1单元",
                rtsp_url="rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101",
            ),
            Elevator(
                id="missing-url",
                name="未配置视频流",
                rtsp_url="",
            ),
        ],
    )
    client = install_runtime(SystemConfig(), elevator_service=elevator_service)

    try:
        response = client.get("/api/config/rust-engine/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert captured["force"] is True
        assert captured["channels"] == [
            {
                "elevator_id": "pilot-a",
                "elevator_name": "2栋1单元",
                "rtsp_url": "rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101",
                "process_interval_ms": 100,
                "frame_skip": 0,
            }
        ]
        assert payload["snapshot"]["channel_count"] == 1
        assert payload["snapshot"]["channels"][0]["elevator_id"] == "pilot-a"
    finally:
        restore_runtime(previous)


def test_rust_engine_channel_probe_uses_runtime_elevator(monkeypatch):
    previous = {
        "system_config": main_module.system_config,
        "elevator_service": main_module.elevator_service,
    }
    captured = {}

    class FakeStreamProbeService:
        def probe(self, elevator, *, timeout_seconds=2.0):
            captured["elevator"] = elevator
            captured["timeout_seconds"] = timeout_seconds
            return {
                "elevator_id": elevator.id,
                "elevator_name": elevator.name,
                "status": "first_frame_ok",
                "supported": True,
                "connected": True,
                "first_frame_available": True,
                "elapsed_ms": 128,
                "frame_width": 1280,
                "frame_height": 720,
                "summary": "已取得首帧",
                "next_action": "可进入下一阶段取流迁移评估",
            }

    target_elevator = Elevator(
        id="pilot-a",
        name="2栋1单元",
        rtsp_url="rtsp://127.0.0.1:8554/test",
    )
    elevator_service = SimpleNamespace(get_elevator=lambda elevator_id: target_elevator if elevator_id == "pilot-a" else None)
    monkeypatch.setattr("backend.api.config.StreamProbeService", FakeStreamProbeService)
    client = install_runtime(SystemConfig(), elevator_service=elevator_service)

    try:
        response = client.post("/api/config/rust-engine/channels/pilot-a/probe")

        assert response.status_code == 200
        payload = response.json()
        assert captured["elevator"] is target_elevator
        assert captured["timeout_seconds"] == 2.0
        assert payload["summary"] == "已取得首帧"
        assert payload["first_frame_available"] is True
    finally:
        restore_runtime(previous)


def test_rust_engine_channel_probe_returns_404_for_missing_elevator():
    previous = {
        "system_config": main_module.system_config,
        "elevator_service": main_module.elevator_service,
    }
    elevator_service = SimpleNamespace(get_elevator=lambda elevator_id: None)
    client = install_runtime(SystemConfig(), elevator_service=elevator_service)

    try:
        response = client.post("/api/config/rust-engine/channels/missing/probe")

        assert response.status_code == 404
        assert response.json()["detail"] == "电梯不存在"
    finally:
        restore_runtime(previous)
