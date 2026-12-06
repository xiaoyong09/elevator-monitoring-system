import queue
import sys
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.models.elevator import Elevator  # noqa: E402
from backend.services.voice_service import DefaultCameraAudioRenderer, VoiceService  # noqa: E402


class FakeRenderer:
    def __init__(self, asset_path: str = "build/fake-camera-audio.wav"):
        self.asset_path = asset_path
        self.calls = []

    def render(self, *, text: str, preset_key: str):
        self.calls.append({"text": text, "preset_key": preset_key})
        return self.asset_path


class FakeAdapter:
    def __init__(
        self,
        *,
        supported: bool = True,
        accepted: bool = True,
        status: str = "delivered",
        message: str = "camera_delivered",
        backend: str = "hikvision_isapi_talkback",
        suggested_actions=None,
        missing_requirements=None,
    ):
        self.supported = supported
        self.accepted = accepted
        self.status = status
        self.message = message
        self.backend = backend
        self.suggested_actions = list(suggested_actions or [])
        self.missing_requirements = list(missing_requirements or [])
        self.calls = []

    def describe(self, elevator):
        return {
            "supported": self.supported,
            "status": self.status if not self.supported else "ready",
            "message": self.message,
            "suggested_actions": list(self.suggested_actions),
            "missing_requirements": list(self.missing_requirements),
        }

    def deliver(self, request):
        self.calls.append(request)
        return {
            "accepted": self.accepted,
            "status": self.status,
            "message": self.message,
            "delivery_backend": self.backend,
        }


class FakeTTSResponse:
    headers = {"content-type": "audio/wav"}
    content = b"RIFFfake-custom-tts-wave"

    def raise_for_status(self):
        return None


class FakeTTSClient:
    def __init__(self):
        self.requests = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url, **kwargs):
        self.requests.append({"url": url, **kwargs})
        return FakeTTSResponse()


def make_elevator(*, rtsp_url: str, has_audio: bool = True, camera_ip: str = ""):
    return Elevator(
        id="elevator-1",
        name="Voice Elevator",
        location="Lobby",
        camera_ip=camera_ip,
        rtsp_url=rtsp_url,
        has_audio=has_audio,
    )


def make_service(*, adapters=None, renderer=None):
    service = VoiceService(enabled=True)
    service._adapter_registry = dict(adapters or {})
    service._camera_audio_renderer = renderer or FakeRenderer()
    service.is_runtime_available = lambda: True
    service._execute_task = lambda task: False
    return service


def test_play_test_message_prefers_camera_adapter_for_hikvision():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.20:554/Streaming/Channels/101",
        camera_ip="192.168.1.20",
        has_audio=True,
    )

    result = service.play_test_message("现场测试语音", synchronous=True, elevator=elevator)

    assert result["accepted"] is True
    assert result["message"] == "camera_delivered"
    assert result["delivery_target"] == "camera_speaker"
    assert result["camera_delivery_supported"] is True
    assert result["camera_delivery_status"] == "delivered"
    assert result["camera_delivery_backend"] == "hikvision_isapi_talkback"
    assert len(adapter.calls) == 1
    assert renderer.calls == [{"text": "现场测试语音", "preset_key": ""}]


def test_play_preset_result_returns_structured_camera_delivery_payload():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.26:554/Streaming/Channels/101",
        camera_ip="192.168.1.26",
        has_audio=True,
    )

    result = service.play_preset_result("trap_warning", elevator=elevator)

    assert result["accepted"] is True
    assert result["preset_key"] == "trap_warning"
    assert result["text"] == service.PRESET_MESSAGES["trap_warning"]
    assert result["delivery_target"] == "camera_speaker"
    assert result["camera_delivery_backend"] == "hikvision_isapi_talkback"
    assert renderer.calls == [{"text": service.PRESET_MESSAGES["trap_warning"], "preset_key": "trap_warning"}]


def test_play_preset_result_uses_configured_voice_preset_message():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = VoiceService(
        enabled=True,
        preset_messages={
            "trap_warning": "请保持冷静，物业和救援人员已收到通知。",
            "unknown": "ignored",
        },
    )
    service._adapter_registry = {"hikvision_isapi_talkback": adapter}
    service._camera_audio_renderer = renderer
    service.is_runtime_available = lambda: True
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.26:554/Streaming/Channels/101",
        camera_ip="192.168.1.26",
        has_audio=True,
    )

    result = service.play_preset_result("trap_warning", elevator=elevator)

    assert result["accepted"] is True
    assert result["text"] == "请保持冷静，物业和救援人员已收到通知。"
    assert renderer.calls == [{"text": "请保持冷静，物业和救援人员已收到通知。", "preset_key": "trap_warning"}]
    assert "unknown" not in service.get_preset_messages()


def test_play_test_message_returns_structured_camera_failure_without_crashing():
    renderer = FakeRenderer()
    adapter = FakeAdapter(
        accepted=False,
        status="delivery_failed",
        message="camera_timeout",
        backend="hikvision_isapi_talkback",
    )
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.21:554/Streaming/Channels/101",
        camera_ip="192.168.1.21",
        has_audio=True,
    )

    result = service.play_test_message("现场测试语音", synchronous=True, elevator=elevator)

    assert result["accepted"] is False
    assert result["message"] == "camera_delivery_failed"
    assert result["delivery_target"] == "none"
    assert result["camera_delivery_status"] == "delivery_failed"
    assert result["camera_delivery_message"] == "camera_timeout"
    assert result["camera_delivery_backend"] == "hikvision_isapi_talkback"


def test_play_test_message_blocks_unknown_camera_before_voice_runtime_gate():
    service = make_service()
    service.enabled = False
    local_calls = []
    service._execute_task = lambda task: local_calls.append(task) or True
    elevator = make_elevator(
        rtsp_url="rtsp://192.168.88.10/live",
        camera_ip="192.168.88.10",
        has_audio=True,
    )

    result = service.play_test_message("field voice check", synchronous=True, elevator=elevator)

    assert result["accepted"] is False
    assert result["message"] == "camera_delivery_blocked"
    assert result["delivery_target"] == "none"
    assert result["camera_delivery_attempted"] is False
    assert result["camera_vendor"] == "unknown"
    assert result["camera_delivery_status"] == "vendor_unknown"
    assert result["camera_delivery_supported"] is False
    assert local_calls == []


def test_play_test_message_blocks_required_missing_elevator_before_local_speaker_playback():
    service = make_service()
    local_calls = []
    service._execute_task = lambda task: local_calls.append(task) or True

    result = service.play_test_message(
        "field voice check",
        synchronous=True,
        elevator=None,
        require_elevator=True,
    )

    assert result["accepted"] is False
    assert result["message"] == "camera_delivery_blocked"
    assert result["delivery_target"] == "none"
    assert result["camera_delivery_attempted"] is False
    assert result["camera_vendor"] == "unknown"
    assert result["camera_delivery_status"] == "not_evaluated"
    assert result["camera_route_strategy"] == "not_selected"
    assert local_calls == []


def test_play_preset_result_can_fallback_to_local_speaker_after_camera_delivery_failure():
    renderer = FakeRenderer()
    adapter = FakeAdapter(
        accepted=False,
        status="delivery_failed",
        message="camera_timeout",
        backend="hikvision_isapi_talkback",
    )
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    service._execute_task = lambda task: True
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.27:554/Streaming/Channels/101",
        camera_ip="192.168.1.27",
        has_audio=True,
    )

    result = service.play_preset_result("door_block", elevator=elevator, allow_local_fallback=True)

    assert result["accepted"] is True
    assert result["message"] == "fallback_local_played"
    assert result["delivery_target"] == "local_speaker"
    assert result["camera_delivery_status"] == "delivery_failed"
    assert result["camera_delivery_message"] == "camera_timeout"
    assert result["fallback_used"] is True
    assert result["fallback_message"] == "local_fallback_played"


def test_dahua_delivery_reports_nvr_required_instead_of_missing_adapter():
    service = make_service(
        adapters={
            "dahua_netsdk_talkback": FakeAdapter(
                supported=False,
                accepted=False,
                status="nvr_required",
                message="当前型号需要硬盘录像机或厂商 SDK 对讲链路",
                backend="dahua_netsdk_talkback",
                missing_requirements=["当前型号需要硬盘录像机或厂商 SDK 对讲链路"],
                suggested_actions=["先接入大华 NVR 或补充 NetSDK 对讲适配器"],
            )
        }
    )
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.22:554/cam/realmonitor?channel=1&subtype=0",
        camera_ip="192.168.1.22",
        has_audio=True,
    )

    capability = service.describe_delivery_capability(elevator=elevator)

    assert capability["camera_vendor"] == "dahua"
    assert capability["camera_delivery_supported"] is False
    assert capability["camera_delivery_status"] == "nvr_required"
    assert any("NVR" in item or "SDK" in item for item in capability["camera_missing_requirements"])


def test_voice_service_capability_queries_delegate_to_camera_capability_service():
    service = VoiceService(enabled=False)
    calls = []

    class CapabilityStub:
        def describe_delivery_capability(self, elevator=None):
            calls.append(elevator)
            return {"camera_vendor": "stubbed", "delivery_summary": "delegated"}

    elevator = SimpleNamespace(camera_vendor="hikvision")
    service.camera_capability_service = CapabilityStub()

    capability = service.describe_delivery_capability(elevator=elevator)

    assert capability["camera_vendor"] == "stubbed"
    assert calls == [elevator]


def test_alarm_presets_can_use_camera_delivery_with_elevator_context():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.23:554/Streaming/Channels/101",
        camera_ip="192.168.1.23",
        has_audio=True,
    )

    trap_accepted = service.speak_trap_alarm(elevator=elevator)
    door_accepted = service.speak_door_block(elevator=elevator)

    assert trap_accepted is True
    assert door_accepted is True
    assert len(adapter.calls) == 2
    assert renderer.calls[0]["preset_key"] == "trap_warning"
    assert renderer.calls[1]["preset_key"] == "door_block"


def test_tip_preset_can_use_camera_delivery_with_elevator_context():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.25:554/Streaming/Channels/101",
        camera_ip="192.168.1.25",
        has_audio=True,
    )

    tip_accepted = service.speak_tip(elevator=elevator)

    assert tip_accepted is True
    assert len(adapter.calls) == 1
    assert renderer.calls == [{"text": service.PRESET_MESSAGES["trap_tip"], "preset_key": "trap_tip"}]


def test_hikvision_ds_ipc_k34h_lt_uses_hikvision_isapi_talkback_route():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = Elevator(
        id="elevator-hikvision-k34h",
        name="Hikvision K34H Elevator",
        location="South Lobby",
        camera_ip="192.168.1.88",
        rtsp_url="rtsp://admin:pass@192.168.1.88:554/Streaming/Channels/101",
        has_audio=True,
        camera_vendor="hikvision",
        camera_model="DS-IPC-K34H-LT",
    )

    capability = service.describe_delivery_capability(elevator=elevator)
    result = service.play_preset_result("door_block", elevator=elevator)

    assert capability["camera_vendor"] == "hikvision"
    assert capability["camera_model"] == "DS-IPC-K34H-LT"
    assert capability["camera_route_strategy"] == "vendor_sdk_required"
    assert capability["camera_protocol_family"] == "isapi_sdk"
    assert capability["camera_adapter_key"] == "hikvision_isapi_talkback"
    assert capability["camera_delivery_supported"] is True
    assert capability["camera_delivery_status"] == "ready"
    assert result["accepted"] is True
    assert result["delivery_target"] == "camera_speaker"
    assert result["camera_delivery_backend"] == "hikvision_isapi_talkback"
    assert len(adapter.calls) == 1


def test_custom_http_tts_provider_renders_audio_before_camera_delivery(monkeypatch):
    tts_client = FakeTTSClient()
    client_kwargs = []
    monkeypatch.setattr(
        "backend.services.voice_service.httpx.Client",
        lambda *args, **kwargs: client_kwargs.append(kwargs) or tts_client,
    )
    adapter = FakeAdapter()
    service = VoiceService(
        enabled=True,
        tts_provider="custom_http",
        custom_tts_provider="custom_http",
        custom_tts_endpoint="https://tts.example.test/render",
        custom_tts_api_key="tts-secret",
        custom_tts_voice_id="voice-007",
    )
    service._adapter_registry = {"hikvision_isapi_talkback": adapter}
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.28:554/Streaming/Channels/101",
        camera_ip="192.168.1.28",
        has_audio=True,
    )

    result = service.play_test_message("现场测试语音", synchronous=True, elevator=elevator)

    assert result["accepted"] is True
    assert result["delivery_target"] == "camera_speaker"
    assert result["camera_delivery_backend"] == "hikvision_isapi_talkback"
    assert result["tts_provider"] == "custom_http"
    assert result["tts_render_status"] == "rendered"
    assert result["tts_render_message"] == "custom_http_rendered"
    assert result["tts_voice_id"] == "voice-007"
    assert client_kwargs[0]["trust_env"] is False
    assert tts_client.requests == [
        {
            "url": "https://tts.example.test/render",
            "json": {
                "text": "现场测试语音",
                "voice_id": "voice-007",
                "preset_key": "",
                "format": "wav",
                "speed": 1.0,
            },
            "headers": {
                "Authorization": "Bearer tts-secret",
                "Accept": "audio/wav,application/json",
            },
        }
    ]
    assert len(adapter.calls) == 1


def test_custom_http_tts_provider_renders_audio_for_local_playback(monkeypatch):
    tts_client = FakeTTSClient()
    played_paths = []
    monkeypatch.setattr(
        "backend.services.voice_service.httpx.Client",
        lambda *args, **kwargs: tts_client,
    )
    service = VoiceService(
        enabled=True,
        tts_provider="custom_http",
        custom_tts_provider="custom_http",
        custom_tts_endpoint="https://tts.example.test/render",
        custom_tts_api_key="tts-secret",
        custom_tts_voice_id="voice-local",
    )
    service._play_pyttsx3 = lambda text: False
    service._play_rendered_audio_file = lambda path: played_paths.append(path) or True

    result = service.play_test_message("local custom voice", synchronous=True)

    assert result["accepted"] is True
    assert result["delivery_target"] == "local_speaker"
    assert result["tts_provider"] == "custom_http"
    assert len(played_paths) == 1
    assert tts_client.requests[0]["json"]["text"] == "local custom voice"
    assert tts_client.requests[0]["json"]["voice_id"] == "voice-local"


def test_windows_local_pyttsx3_playback_uses_isolated_system_speech(monkeypatch):
    import backend.services.voice_service as voice_module

    init_calls = []
    spoken = []

    monkeypatch.setattr(voice_module, "_is_windows_runtime", lambda: True)
    monkeypatch.setattr(voice_module, "PYTTSX3_AVAILABLE", True)
    monkeypatch.setattr(VoiceService, "_init_pyttsx3", lambda self: init_calls.append("init"))

    service = VoiceService(enabled=True)
    service._play_with_windows_speech = lambda text: spoken.append(text) or True

    first = service.play_test_message("first local check", synchronous=True)
    second = service.play_test_message("second local check", synchronous=True)

    assert init_calls == []
    assert service._tts_engine is None
    assert first["accepted"] is True
    assert first["message"] == "played"
    assert second["accepted"] is True
    assert second["message"] == "played"
    assert spoken == ["first local check", "second local check"]


def test_windows_camera_audio_renderer_prefers_system_speech_before_pyttsx3(monkeypatch):
    import backend.services.voice_service as voice_module

    class Pyttsx3Bomb:
        def init(self):
            raise AssertionError("pyttsx3 should not be used before System.Speech on Windows")

    rendered = []
    service = VoiceService(enabled=False)
    renderer = DefaultCameraAudioRenderer(service)

    def fake_render_with_windows_speech(*, text, output_path):
        rendered.append(text)
        output_path.write_bytes(b"RIFFfake-wave")

    monkeypatch.setattr(voice_module, "_is_windows_runtime", lambda: True)
    monkeypatch.setattr(voice_module, "PYTTSX3_AVAILABLE", True)
    monkeypatch.setattr(voice_module, "pyttsx3", Pyttsx3Bomb(), raising=False)
    monkeypatch.setattr(renderer, "_render_with_windows_speech", fake_render_with_windows_speech)

    asset_path = Path(renderer.render(text="camera render check", preset_key=""))

    try:
        assert rendered == ["camera render check"]
        assert asset_path.exists()
        assert asset_path.read_bytes() == b"RIFFfake-wave"
    finally:
        renderer.service._cleanup_camera_audio_asset(asset_path)


def test_local_pyttsx3_playback_recovers_from_previous_engine_failure(monkeypatch):
    import backend.services.voice_service as voice_module

    class FakeEngine:
        def __init__(self, *, fail=False):
            self.fail = fail
            self.spoken = []
            self.stopped = False

        def say(self, text):
            self.spoken.append(text)

        def runAndWait(self):
            if self.fail:
                raise RuntimeError("run loop already started")

        def stop(self):
            self.stopped = True

    engines = [FakeEngine(fail=True), FakeEngine()]
    created = []

    def fake_init(self):
        engine = engines.pop(0)
        created.append(engine)
        self._tts_engine = engine

    monkeypatch.setattr(voice_module, "_is_windows_runtime", lambda: False)
    monkeypatch.setattr(VoiceService, "_init_pyttsx3", fake_init)
    monkeypatch.setattr(voice_module, "PYTTSX3_AVAILABLE", True)
    service = VoiceService(enabled=True)
    service._play_with_windows_speech = lambda text: False

    first = service.play_test_message("first local check", synchronous=True)
    second = service.play_test_message("second local check", synchronous=True)

    assert first["accepted"] is False
    assert first["message"] == "voice_play_failed"
    assert second["accepted"] is True
    assert second["message"] == "played"
    assert created[0].stopped is True
    assert created[1].spoken == ["second local check"]


def test_local_voice_queue_is_bounded_and_reports_overflow(monkeypatch):
    monkeypatch.setattr(VoiceService, "_is_runtime_available_impl", lambda self: True)
    service = VoiceService(enabled=True)
    service._queue_maxsize = 1
    service._queue = queue.Queue(maxsize=1)

    first = service.speak("first local prompt")
    second = service.speak("second local prompt")
    status = service.get_runtime_status()

    assert first is True
    assert second is False
    assert service._queue.get_nowait()["text"] == "first local prompt"
    assert status["queue_size"] == 1
    assert status["queue_maxsize"] == 1
    assert status["queue_overflow_count"] == 1


def test_voice_play_loop_keeps_running_after_task_exception():
    service = VoiceService(enabled=True)
    handled = []

    def fake_execute(task):
        handled.append(task["text"])
        if task["text"] == "broken":
            raise RuntimeError("synthetic playback failure")
        service._playing = False
        return True

    service._execute_task = fake_execute
    service._queue.put_nowait({"text": "broken", "preset": ""})
    service._queue.put_nowait({"text": "next", "preset": ""})
    service._playing = True

    service._play_loop()

    assert handled == ["broken", "next"]


def test_custom_http_tts_missing_configuration_blocks_before_camera_delivery():
    adapter = FakeAdapter()
    service = VoiceService(
        enabled=True,
        tts_provider="custom_http",
        custom_tts_provider="custom_http",
        custom_tts_endpoint="",
        custom_tts_api_key="",
        custom_tts_voice_id="",
    )
    service._adapter_registry = {"hikvision_isapi_talkback": adapter}
    elevator = make_elevator(
        rtsp_url="rtsp://admin:pass@192.168.1.29:554/Streaming/Channels/101",
        camera_ip="192.168.1.29",
        has_audio=True,
    )

    result = service.play_test_message("现场测试语音", synchronous=True, elevator=elevator)

    assert result["accepted"] is False
    assert result["message"] == "voice_runtime_unavailable"
    assert result["delivery_target"] == "none"
    assert result["tts_provider"] == "custom_http"
    assert result["tts_render_status"] == "not_configured"
    assert result["tts_render_message"] == "custom_tts_endpoint_missing"
    assert len(adapter.calls) == 0


def test_ezviz_h4_local_rtsp_uses_hikvision_compatible_talkback_route():
    renderer = FakeRenderer()
    adapter = FakeAdapter()
    service = make_service(adapters={"hikvision_isapi_talkback": adapter}, renderer=renderer)
    elevator = Elevator(
        id="elevator-ezviz-local",
        name="Ezviz Local Elevator",
        location="North Lobby",
        camera_ip="192.168.1.24",
        rtsp_url="rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
        has_audio=True,
        camera_vendor="ezviz",
        camera_model="CS-H4-V201-1H3WKFL",
    )

    capability = service.describe_delivery_capability(elevator=elevator)
    result = service.play_test_message("挡门语音测试", synchronous=True, elevator=elevator)

    assert capability["camera_vendor"] == "ezviz"
    assert capability["camera_model"] == "CS-H4-V201-1H3WKFL"
    assert capability["camera_route_strategy"] == "local_hikvision_compatible"
    assert capability["camera_protocol_family"] == "isapi_sdk"
    assert capability["camera_adapter_key"] == "hikvision_isapi_talkback"
    assert capability["camera_delivery_supported"] is True
    assert capability["camera_delivery_status"] == "ready"
    assert result["accepted"] is True
    assert result["delivery_target"] == "camera_speaker"
    assert result["camera_delivery_backend"] == "hikvision_isapi_talkback"
    assert len(adapter.calls) == 1
