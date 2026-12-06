import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.services.rust_monitor_engine_adapter import RustMonitorEngineAdapter


def test_rust_monitor_engine_adapter_parses_self_check_json():
    def fake_runner(command, **kwargs):
        assert command == [str(Path("monitor-engine.exe")), "self-check"]
        assert kwargs["timeout"] == 2.0
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "engine_name": "Rust 监控引擎",
                    "status": "ready",
                    "channel_count": 0,
                    "running_count": 0,
                    "channels": [],
                },
                ensure_ascii=False,
            ),
            stderr="",
        )

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=fake_runner,
        timeout_seconds=2.0,
        cache_ttl_seconds=0,
    )

    status = adapter.self_check()

    assert status["available"] is True
    assert status["health_label"] == "就绪"
    assert status["summary"] == "Rust 监控引擎自检通过"
    assert status["snapshot"]["engine_name"] == "Rust 监控引擎"
    assert status["snapshot"]["channel_count"] == 0


def test_rust_monitor_engine_adapter_passes_channel_contracts_to_self_check():
    captured = {}

    def fake_runner(command, **kwargs):
        captured["command"] = command
        channels = json.loads(command[3])
        assert channels == [
            {
                "elevator_id": "pilot-a",
                "elevator_name": "2栋1单元",
                "rtsp_url": "rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101",
                "process_interval_ms": 100,
                "frame_skip": 0,
            }
        ]
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "engine_name": "Rust 监控引擎",
                    "status": "ready",
                    "channel_count": 1,
                    "running_count": 0,
                    "channels": [
                        {
                            "elevator_id": "pilot-a",
                            "elevator_name": "2栋1单元",
                            "state": "registered",
                            "connected": False,
                            "latest_frame_available": False,
                            "frames_processed": 0,
                            "read_failures": 0,
                            "process_interval_ms": 100,
                            "frame_skip": 0,
                            "source_mask": "rtsp://***:***@192.168.1.64:554/Streaming/Channels/101",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            stderr="",
        )

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=fake_runner,
        cache_ttl_seconds=0,
    )

    status = adapter.self_check(
        channels=[
            {
                "elevator_id": "pilot-a",
                "elevator_name": "2栋1单元",
                "rtsp_url": "rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101",
            },
            {
                "elevator_id": "missing-url",
                "elevator_name": "未配置视频流",
                "rtsp_url": "",
            },
        ]
    )

    assert captured["command"][:3] == [str(Path("monitor-engine.exe")), "self-check", "--channels-json"]
    assert status["snapshot"]["channel_count"] == 1
    assert status["snapshot"]["channels"][0]["state"] == "registered"
    assert "secret" not in status["snapshot"]["channels"][0]["source_mask"]
    assert status["snapshot"]["channels"][0]["stream_scheme"] == "rtsp"
    assert status["snapshot"]["channels"][0]["stream_runtime_support"] is True
    assert status["snapshot"]["channels"][0]["readiness_label"] == "可进入取流验证"
    assert status["snapshot"]["channels"][0]["readiness_tone"] == "green"
    assert status["snapshot"]["channels"][0]["next_action"] == "下一步可进行取流试跑"


def test_rust_monitor_engine_adapter_marks_unsupported_channel_scheme():
    def fake_runner(command, **kwargs):
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "engine_name": "Rust 监控引擎",
                    "status": "ready",
                    "channel_count": 1,
                    "running_count": 0,
                    "channels": [
                        {
                            "elevator_id": "ezviz-a",
                            "elevator_name": "萤石云通道",
                            "state": "registered",
                            "connected": False,
                            "latest_frame_available": False,
                            "frames_processed": 0,
                            "read_failures": 0,
                            "process_interval_ms": 100,
                            "frame_skip": 0,
                            "source_mask": "ezopen://open.ys7.com/ABCDEF/1.live",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            stderr="",
        )

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=fake_runner,
        cache_ttl_seconds=0,
    )

    status = adapter.self_check(
        channels=[
            {
                "elevator_id": "ezviz-a",
                "elevator_name": "萤石云通道",
                "rtsp_url": "ezopen://open.ys7.com/ABCDEF/1.live",
            },
        ]
    )

    channel = status["snapshot"]["channels"][0]
    assert channel["stream_scheme"] == "ezopen"
    assert channel["stream_runtime_support"] is False
    assert channel["readiness_label"] == "需改为本地直连"
    assert channel["readiness_tone"] == "warning"
    assert channel["next_action"] == "先改为摄像头可直连的视频流地址"


def test_rust_monitor_engine_adapter_reports_missing_binary_without_crashing():
    def missing_runner(command, **kwargs):
        raise FileNotFoundError("monitor-engine.exe")

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=missing_runner,
        cache_ttl_seconds=0,
    )

    status = adapter.self_check()

    assert status["available"] is False
    assert status["health_label"] == "未接入"
    assert status["summary"] == "Rust 监控引擎未找到"
    assert "ELEVATOR_MONITOR_RUST_ENGINE" in " ".join(status["suggested_actions"])


def test_rust_monitor_engine_adapter_reports_invalid_json_as_unavailable():
    def invalid_runner(command, **kwargs):
        return SimpleNamespace(returncode=0, stdout="not json", stderr="")

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=invalid_runner,
        cache_ttl_seconds=0,
    )

    status = adapter.self_check()

    assert status["available"] is False
    assert status["health_label"] == "异常"
    assert status["summary"] == "Rust 监控引擎自检输出无法解析"


def test_rust_monitor_engine_adapter_caches_self_check_result():
    calls = {"count": 0}

    def fake_runner(command, **kwargs):
        calls["count"] += 1
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"engine_name": "缓存测试", "status": "ready"}),
            stderr="",
        )

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=fake_runner,
        cache_ttl_seconds=60,
    )

    first = adapter.self_check()
    second = adapter.self_check()

    assert first == second
    assert calls["count"] == 1


@pytest.mark.parametrize(
    "status_value, expected_label",
    [
        ("ready", "就绪"),
        ("unknown", "待确认"),
        ("", "待确认"),
    ],
)
def test_rust_monitor_engine_adapter_localizes_status(status_value, expected_label):
    def fake_runner(command, **kwargs):
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"engine_name": "状态测试", "status": status_value}),
            stderr="",
        )

    adapter = RustMonitorEngineAdapter(
        binary_path=Path("monitor-engine.exe"),
        runner=fake_runner,
        cache_ttl_seconds=0,
    )

    assert adapter.self_check()["health_label"] == expected_label
