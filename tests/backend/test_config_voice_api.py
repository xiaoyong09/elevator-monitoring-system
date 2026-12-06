import shutil
import sys
import uuid
import json
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402
from backend.services.voice_service import VoiceService  # noqa: E402


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_test_runtime(db_service, alarm_service, elevator_service, system_config):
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

    return previous, TestClient(main_module.app)


def restore_test_runtime(previous):
    main_module.db_service = previous["db_service"]
    main_module.alarm_service = previous["alarm_service"]
    main_module.voice_service = previous["voice_service"]
    main_module.elevator_service = previous["elevator_service"]
    main_module.system_config = previous["system_config"]
    set_alarm_service(previous["alarm_service"])
    set_elevator_service(previous["elevator_service"])
    set_config(previous["system_config"])


def test_voice_test_route_blocks_missing_elevator_before_disabled_runtime():
    temp_dir = make_test_dir("voice-config")
    db_path = temp_dir / "voice-config.db"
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

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["accepted"] is False
        assert payload["message"] == "camera_delivery_blocked"
        assert payload["enabled"] is False
        assert payload["runtime_available"] is False
        assert payload["queue_size"] == 0
        assert payload["delivery_target"] == "none"
        assert payload["field_result"] == "camera_blocked"
        assert payload["camera_blocked_reason"] == "not_selected"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_blocks_unknown_camera_before_disabled_voice_runtime():
    temp_dir = make_test_dir("voice-config-unknown-camera")
    db_path = temp_dir / "voice-config-unknown-camera.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Unknown Camera Elevator",
        rtsp_url="rtsp://192.168.88.10/live",
        location="Voice Lobby",
        camera_ip="192.168.88.10",
        has_audio=True,
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["accepted"] is False
        assert payload["message"] == "camera_delivery_blocked"
        assert payload["delivery_target"] == "none"
        assert payload["camera_vendor"] == "unknown"
        assert payload["camera_delivery_status"] == "vendor_unknown"
        assert payload["field_result"] == "camera_blocked"
        assert payload["camera_blocked_reason"] == "vendor_unknown"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_treats_tts_as_optional_when_voice_is_enabled(monkeypatch):
    temp_dir = make_test_dir("voice-config-tts-optional")
    db_path = temp_dir / "voice-config-tts-optional.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Voice Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.20:554/Streaming/Channels/101",
        location="Voice Lobby",
        camera_ip="192.168.1.20",
        has_audio=True,
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    monkeypatch.setattr(VoiceService, "_init_pyttsx3", lambda self: None)
    monkeypatch.setattr(VoiceService, "_is_runtime_available_impl", lambda self: True)
    monkeypatch.setattr(
        VoiceService,
        "_deliver_camera_audio",
        lambda self, **kwargs: {
            "accepted": True,
            "message": "camera_delivered",
            "delivery_target": "camera_speaker",
            "camera_delivery_attempted": True,
            "camera_delivery_status": "delivered",
            "camera_delivery_backend": "hikvision_isapi_talkback",
            "camera_delivery_message": "",
        },
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["accepted"] is True
        assert payload["message"] == "camera_delivered"
        assert payload["enabled"] is True
        assert payload["delivery_target"] == "camera_speaker"
        assert payload["field_result"] == "camera_delivered"
        assert payload["tts_provider"] == "local"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_blocks_missing_elevator_even_when_local_speaker_can_play(monkeypatch):
    temp_dir = make_test_dir("voice-config-missing-elevator")
    db_path = temp_dir / "voice-config-missing-elevator.db"
    log_dir = temp_dir / "logs"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        log_path=str(log_dir),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    monkeypatch.setattr(VoiceService, "_init_pyttsx3", lambda self: None)
    monkeypatch.setattr(VoiceService, "_is_runtime_available_impl", lambda self: True)
    monkeypatch.setattr(VoiceService, "_execute_task", lambda self, task: True)

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["accepted"] is False
        assert payload["message"] == "camera_delivery_blocked"
        assert payload["delivery_target"] == "none"
        assert payload["camera_delivery_status"] == "not_evaluated"
        assert payload["field_result"] == "camera_blocked"
        assert payload["camera_blocked_reason"] == "not_selected"
        assert payload["suggested_actions"]

        events = [
            json.loads(line)
            for line in (log_dir / "audit.log").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        event = events[-1]
        assert event["action"] == "voice.test"
        assert event["resource_name"] == "未选择电梯"
        assert event["details"]["accepted"] is False
        assert event["details"]["delivery_target"] == "none"
        assert event["details"]["field_result"] == "camera_blocked"
        assert event["details"]["camera_blocked_reason"] == "not_selected"
        assert event["details"]["camera_vendor"] == "unknown"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_dispatches_blocking_playback_to_threadpool(monkeypatch):
    temp_dir = make_test_dir("voice-config-threadpool")
    db_path = temp_dir / "voice-config-threadpool.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    import backend.api.config as config_api

    dispatched = []

    async def fake_run_in_threadpool(func, *args, **kwargs):
        dispatched.append(getattr(func, "__name__", "anonymous"))
        return func(*args, **kwargs)

    def fake_play_test_message(self, text=None, synchronous=True, elevator=None, require_elevator=False):
        assert require_elevator is True
        return {
            "accepted": False,
            "message": "voice_play_failed",
            "enabled": True,
            "engine": self.engine,
            "runtime_available": True,
            "queue_size": 0,
            "delivery_target": "none",
            "camera_delivery_status": "not_evaluated",
        }

    monkeypatch.setattr(config_api, "run_in_threadpool", fake_run_in_threadpool, raising=False)
    monkeypatch.setattr(VoiceService, "_init_pyttsx3", lambda self: None)
    monkeypatch.setattr(VoiceService, "_is_runtime_available_impl", lambda self: True)
    monkeypatch.setattr(VoiceService, "play_test_message", fake_play_test_message)

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        assert dispatched == ["_run_voice_test"]
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_update_config_accepts_custom_tts_provider_without_exposing_secret():
    temp_dir = make_test_dir("voice-config-custom-tts")
    db_path = temp_dir / "voice-config-custom-tts.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=True,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.put(
            "/api/config",
            json={
                "tts_provider": "custom_http",
                "custom_tts_provider": "custom_http",
                "custom_tts_endpoint": "https://tts.example.test/render",
                "custom_tts_api_key": "tts-secret",
                "custom_tts_voice_id": "voice-007",
                "custom_tts_format": "wav",
                "custom_tts_speed": 1.2,
                "voice_preset_messages": {
                    "trap_warning": "请保持冷静，物业和救援人员已收到通知。",
                    "door_block": "请勿长时间挡门，请尽快离开门区。",
                    "unknown": "ignored",
                    "trap_tip": "",
                },
            },
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["tts_provider"] == "custom_http"
        assert payload["custom_tts_provider"] == "custom_http"
        assert payload["custom_tts_endpoint"] == "https://tts.example.test/render"
        assert payload["custom_tts_api_key"] == ""
        assert payload["custom_tts_api_key_configured"] is True
        assert payload["custom_tts_voice_id"] == "voice-007"
        assert payload["custom_tts_format"] == "wav"
        assert payload["custom_tts_speed"] == 1.2
        assert payload["voice_preset_messages"]["trap_warning"] == "请保持冷静，物业和救援人员已收到通知。"
        assert payload["voice_preset_messages"]["door_block"] == "请勿长时间挡门，请尽快离开门区。"
        assert payload["voice_preset_messages"]["trap_tip"] == VoiceService.PRESET_MESSAGES["trap_tip"]
        assert "unknown" not in payload["voice_preset_messages"]
        assert getattr(system_config, "custom_tts_api_key") == "tts-secret"
        assert getattr(system_config, "voice_preset_messages")["trap_warning"] == "请保持冷静，物业和救援人员已收到通知。"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_preflight_route_blocks_when_no_elevator_selected():
    temp_dir = make_test_dir("voice-preflight-local")
    db_path = temp_dir / "voice-preflight-local.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=True,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.get("/api/config/voice/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert payload["accepted"] is False
        assert payload["message"] == "camera_delivery_blocked"
        assert payload["enabled"] is True
        assert payload["runtime_available"] is True
        assert payload["delivery_target"] == "none"
        assert payload["camera_route_strategy"] == "not_selected"
        assert payload["camera_delivery_mode"] == "local_only"
        assert payload["camera_blocked_reason"] == "not_selected"
        assert any("电梯" in item for item in payload["suggested_actions"])
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_preflight_route_reports_camera_delivery_path_without_playing_audio():
    temp_dir = make_test_dir("voice-preflight-camera")
    db_path = temp_dir / "voice-preflight-camera.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Preflight Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.20:554/Streaming/Channels/101",
        location="Voice Lobby",
        camera_ip="192.168.1.20",
        has_audio=True,
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=True,
        enable_push=False,
        push_enabled=False,
        tts_enabled=True,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.get("/api/config/voice/preflight", params={"elevator_id": elevator.id})

        assert response.status_code == 200
        payload = response.json()
        assert payload["message"] == "camera_delivery_ready"
        assert payload["enabled"] is True
        assert payload["runtime_available"] is True
        assert payload["camera_vendor"] == "hikvision"
        assert payload["camera_delivery_supported"] is True
        assert payload["camera_delivery_status"] == "ready"
        assert payload["camera_route_strategy"] == "vendor_sdk_required"
        assert payload["camera_protocol_family"] == "isapi_sdk"
        assert payload["camera_delivery_mode"] == "camera_talkback"
        assert payload["camera_adapter_key"] == "hikvision_isapi_talkback"
        assert payload["delivery_target"] == "local_speaker"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_returns_camera_delivery_guidance_for_selected_elevator():
    temp_dir = make_test_dir("voice-capability")
    db_path = temp_dir / "voice-capability.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Voice Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.20:554/Streaming/Channels/101",
        location="Voice Lobby",
        camera_ip="192.168.1.20",
        has_audio=True,
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["accepted"] is False
        assert payload["message"] == "voice_disabled"
        assert payload["camera_vendor"] == "hikvision"
        assert payload["camera_delivery_supported"] is True
        assert payload["camera_delivery_status"] == "ready"
        assert payload["camera_route_strategy"] == "vendor_sdk_required"
        assert payload["camera_protocol_family"] == "isapi_sdk"
        assert payload["camera_delivery_mode"] == "camera_talkback"
        assert payload["camera_adapter_key"] == "hikvision_isapi_talkback"
        assert any("音频" in item or "对讲" in item for item in payload["camera_required_prerequisites"])
        assert payload["camera_missing_requirements"] == []
        assert payload["camera_capability_matrix"]["adapter_key"] == "hikvision_isapi_talkback"
        assert payload["camera_capability_matrix"]["adapter_available"] is True
        assert payload["delivery_target"] == "none"
        assert "suggested_actions" in payload
        assert any("TTS" in action or "语音" in action for action in payload["suggested_actions"])
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_returns_vendor_specific_dahua_matrix():
    temp_dir = make_test_dir("voice-capability-dahua")
    db_path = temp_dir / "voice-capability-dahua.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Dahua Voice Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.21:554/cam/realmonitor?channel=1&subtype=0",
        location="South Lobby",
        camera_ip="192.168.1.21",
        has_audio=True,
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["camera_vendor"] == "dahua"
        assert payload["camera_delivery_status"] == "nvr_required"
        assert payload["camera_route_strategy"] == "vendor_sdk_required"
        assert payload["camera_protocol_family"] == "netsdk"
        assert payload["camera_delivery_mode"] == "camera_talkback"
        assert payload["camera_adapter_key"] == "dahua_netsdk_talkback"
        assert any("音频" in item or "对讲" in item for item in payload["camera_required_prerequisites"])
        assert any("NVR" in item or "SDK" in item for item in payload["camera_missing_requirements"])
        assert payload["camera_capability_matrix"]["route_strategy"] == "vendor_sdk_required"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_routes_ezviz_to_cloud_platform_path():
    temp_dir = make_test_dir("voice-capability-ezviz")
    db_path = temp_dir / "voice-capability-ezviz.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Ezviz Voice Elevator",
        rtsp_url="ezopen://open.ys7.com/ABCDEF123456/1.live",
        location="North Lobby",
        camera_ip="open.ys7.com",
        has_audio=True,
        camera_vendor="ezviz",
        camera_model="CS-H4-V201-1H3WKFL",
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["camera_vendor"] == "ezviz"
        assert payload["camera_model"] == "CS-H4-V201-1H3WKFL"
        assert payload["camera_delivery_status"] == "cloud_only_blocked"
        assert payload["camera_route_strategy"] == "cloud_platform_required"
        assert payload["camera_protocol_family"] == "ezviz_open_platform"
        assert payload["camera_delivery_mode"] == "cloud_talkback"
        assert payload["camera_adapter_key"] == "ezviz_open_platform_talkback"
        assert any("开放平台" in item or "云" in item for item in payload["camera_required_prerequisites"])
        assert any("开放平台" in item or "ezviz" in item.lower() for item in payload["camera_missing_requirements"])
        assert payload["camera_capability_matrix"]["delivery_mode"] == "cloud_talkback"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_routes_ezviz_h4_local_rtsp_through_hikvision_compatibility():
    temp_dir = make_test_dir("voice-capability-ezviz-local")
    db_path = temp_dir / "voice-capability-ezviz-local.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Ezviz Local Voice Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
        location="North Lobby",
        camera_ip="192.168.1.24",
        has_audio=True,
        camera_vendor="ezviz",
        camera_model="CS-H4-V201-1H3WKFL",
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["camera_vendor"] == "ezviz"
        assert payload["camera_model"] == "CS-H4-V201-1H3WKFL"
        assert payload["camera_delivery_supported"] is True
        assert payload["camera_delivery_status"] == "ready"
        assert payload["camera_route_strategy"] == "local_hikvision_compatible"
        assert payload["camera_protocol_family"] == "isapi_sdk"
        assert payload["camera_delivery_mode"] == "camera_talkback"
        assert payload["camera_adapter_key"] == "hikvision_isapi_talkback"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_reports_missing_audio_prerequisite():
    temp_dir = make_test_dir("voice-capability-no-audio")
    db_path = temp_dir / "voice-capability-no-audio.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Muted Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.22:554/Streaming/Channels/101",
        location="Basement",
        camera_ip="192.168.1.22",
        has_audio=False,
    )
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
        auth_enabled=True,
        operator_token="secret-token",
    )

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["camera_vendor"] == "hikvision"
        assert payload["camera_declares_audio"] is False
        assert payload["camera_delivery_status"] == "device_audio_disabled"
        assert payload["camera_route_strategy"] == "vendor_sdk_required"
        assert payload["camera_adapter_key"] == "hikvision_isapi_talkback"
        assert any("音频" in item or "对讲" in item for item in payload["camera_missing_requirements"])
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_voice_test_route_writes_audit_log_with_field_safe_result():
    temp_dir = make_test_dir("voice-audit")
    db_path = temp_dir / "voice-audit.db"
    log_dir = temp_dir / "logs"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Voice Audit Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.21:554/cam/realmonitor?channel=1&subtype=0",
        location="Audit Lobby",
        camera_ip="192.168.1.21",
        has_audio=True,
    )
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

    previous, client = install_test_runtime(
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        system_config=system_config,
    )

    try:
        response = client.post(
            "/api/config/voice/test",
            json={"elevator_id": elevator.id},
            headers={"X-Operator-Token": "secret-token"},
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["test_id"]
        assert payload["tested_at"]
        assert payload["field_result"] == "camera_blocked"
        assert payload["camera_blocked_reason"] == "nvr_required"

        events = [
            json.loads(line)
            for line in (log_dir / "audit.log").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        event = events[-1]
        assert event["action"] == "voice.test"
        assert event["resource_type"] == "voice_test"
        assert event["resource_id"] == payload["test_id"]
        assert event["resource_name"] == elevator.name
        assert event["details"]["elevator_id"] == elevator.id
        assert event["details"]["delivery_target"] == payload["delivery_target"]
        assert event["details"]["camera_delivery_status"] == "nvr_required"
        assert event["details"]["field_result"] == "camera_blocked"
        assert event["details"]["camera_blocked_reason"] == "nvr_required"
    finally:
        restore_test_runtime(previous)
        shutil.rmtree(temp_dir, ignore_errors=True)
