import sys
import uuid
import audioop
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.services.camera_talkback import (  # noqa: E402
    CameraConnectionInfo,
    HikvisionISAPITalkbackAdapter,
    TalkbackRequest,
)


class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


class HikvisionTimeoutClient:
    def __init__(self, *args, **kwargs):
        self.request_calls = []
        self.close_timeouts = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def get(self, url, **kwargs):
        if url.endswith("/capabilities"):
            return FakeResponse(200, "<TwoWayAudio><audioCompressionType>alaw</audioCompressionType></TwoWayAudio>")
        return FakeResponse(404, "")

    def put(self, url, **kwargs):
        if "/open" in url:
            return FakeResponse(200, "<TwoWayAudioSession><sessionId>abc123</sessionId></TwoWayAudioSession>")
        if "/close" in url:
            self.close_timeouts.append(kwargs.get("timeout"))
            return FakeResponse(200, "")
        return FakeResponse(404, "")

    def request(self, method, url, **kwargs):
        self.request_calls.append(
            {
                "method": method,
                "url": url,
                "timeout": kwargs.get("timeout"),
            }
        )
        raise httpx.ReadTimeout("device kept the audio upload response open")


def make_request() -> TalkbackRequest:
    asset_dir = ROOT / "build" / "test-camera-talkback"
    asset_dir.mkdir(parents=True, exist_ok=True)
    audio_path = asset_dir / f"{uuid.uuid4().hex}.wav"
    audio_path.write_bytes(b"unused")
    return TalkbackRequest(
        connection=CameraConnectionInfo(
            host="192.168.1.88",
            username="admin",
            password="pass",
            candidate_http_ports=[None],
        ),
        audio_path=audio_path,
        preset_key="",
        text="现场语音测试",
    )


def test_hikvision_talkback_does_not_claim_timeout_as_delivered_or_replay(monkeypatch):
    adapter = HikvisionISAPITalkbackAdapter()
    client = HikvisionTimeoutClient()
    client_kwargs = []
    held_sessions = []

    monkeypatch.setattr(
        "backend.services.camera_talkback.httpx.Client",
        lambda *args, **kwargs: client_kwargs.append(kwargs) or client,
    )
    monkeypatch.setattr(
        adapter,
        "_build_candidate_payloads",
        lambda _audio_path: [("alaw", b"\x00" * 8000)],
    )
    monkeypatch.setattr(adapter, "_hold_session_for_playback", lambda seconds: held_sessions.append(seconds))

    request = make_request()
    try:
        result = adapter.deliver(request)

        assert result.accepted is False
        assert result.status == "unconfirmed"
        assert result.details["response_uncertain"] is True
        assert len(client.request_calls) == 1
        assert client_kwargs[0]["trust_env"] is False
        assert held_sessions == [0.0]
    finally:
        request.audio_path.unlink(missing_ok=True)


def test_hikvision_talkback_uses_short_cleanup_timeout_after_delivery(monkeypatch):
    adapter = HikvisionISAPITalkbackAdapter()
    client = HikvisionTimeoutClient()
    held_sessions = []

    monkeypatch.setattr(
        "backend.services.camera_talkback.httpx.Client",
        lambda *args, **kwargs: client,
    )
    monkeypatch.setattr(
        adapter,
        "_build_candidate_payloads",
        lambda _audio_path: [("alaw", b"\x00" * 8000)],
    )
    monkeypatch.setattr(adapter, "_hold_session_for_playback", lambda seconds: held_sessions.append(seconds))

    request = make_request()
    try:
        adapter.deliver(request)

        assert client.close_timeouts
        assert len(client.close_timeouts) == 1
        close_timeout = client.close_timeouts[0]
        assert close_timeout is not None
        assert close_timeout.read <= 1.0
        assert close_timeout.write <= 1.0
        assert held_sessions
    finally:
        request.audio_path.unlink(missing_ok=True)


def test_hikvision_candidate_payloads_prepend_leading_silence(monkeypatch):
    adapter = HikvisionISAPITalkbackAdapter()
    pcm = b"\x01\x00\x02\x00\x03\x00\x04\x00"
    silence = b"\x00\x00" * 960

    monkeypatch.setattr(adapter, "_read_pcm_mono_8k", lambda _audio_path: pcm)

    payloads = dict(adapter._build_candidate_payloads(Path("dummy.wav")))

    expected_pcm = silence + pcm
    assert payloads["pcm16le"] == expected_pcm
    assert payloads["alaw"] == audioop.lin2alaw(expected_pcm, 2)
    assert payloads["ulaw"] == audioop.lin2ulaw(expected_pcm, 2)


def test_hikvision_talkback_estimates_session_hold_from_payload_duration():
    adapter = HikvisionISAPITalkbackAdapter()

    alaw_payload = b"\x00" * 16000
    pcm_payload = b"\x00\x00" * 8000

    assert adapter._estimate_payload_duration_seconds("alaw", alaw_payload) == 2.0
    assert adapter._estimate_payload_duration_seconds("ulaw", alaw_payload) == 2.0
    assert adapter._estimate_payload_duration_seconds("pcm16le", pcm_payload) == 1.0
    assert adapter._build_session_hold_seconds("alaw", alaw_payload) == 2.6
