import time

import numpy as np

from backend.services.live_preview_service import (
    LivePreviewManager,
    LivePreviewSettings,
    LivePreviewSource,
    MonitorFramePreviewSource,
    normalize_live_preview_max_width,
    normalize_live_preview_quality,
    normalize_live_preview_target_fps,
)


class FakeCapture:
    def __init__(self, frames):
        self.frames = frames
        self.index = 0
        self.released = False
        self.set_calls = []

    def isOpened(self):
        return not self.released

    def set(self, prop, value):
        self.set_calls.append((prop, value))
        return True

    def read(self):
        if self.released:
            return False, None
        frame = self.frames[self.index % len(self.frames)]
        self.index += 1
        time.sleep(0.005)
        return True, frame.copy()

    def release(self):
        self.released = True


def test_live_preview_source_reads_frames_independently():
    captures = []
    frames = [
        np.full((8, 8, 3), fill_value=64, dtype=np.uint8),
        np.full((8, 8, 3), fill_value=96, dtype=np.uint8),
    ]

    def factory(stream_url, settings):
        capture = FakeCapture(frames)
        captures.append((stream_url, settings, capture))
        return capture

    source = LivePreviewSource(
        "elevator-1",
        "rtsp://camera/live",
        LivePreviewSettings.build(target_fps=30, idle_timeout_seconds=0),
        capture_factory=factory,
    )

    try:
        source.acquire()
        frame, marker = source.wait_for_frame(timeout_seconds=1.0)

        assert marker is not None
        assert frame is not None
        assert frame.shape == (8, 8, 3)
        assert captures[0][0] == "rtsp://camera/live"

        status = source.get_status()
        assert status["state"] == "streaming"
        assert status["latest_frame_available"] is True
        assert status["consumer_count"] == 1
        assert status["target_fps"] == 30
    finally:
        source.release()
        source.stop()

    assert captures[0][2].released is True


def test_live_preview_rtsp_prefers_ffmpeg_tcp_capture(monkeypatch):
    calls = []
    frame = np.full((8, 8, 3), fill_value=64, dtype=np.uint8)
    env_key = "OPENCV_FFMPEG_CAPTURE_OPTIONS"
    monkeypatch.setenv(env_key, "previous;value")

    def fake_video_capture(*args):
        calls.append(
            {
                "args": args,
                "ffmpeg_options": __import__("os").environ.get(env_key),
            }
        )
        return FakeCapture([frame])

    monkeypatch.setattr("backend.services.live_preview_service.cv2.VideoCapture", fake_video_capture)

    source = LivePreviewSource(
        "elevator-1",
        "rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
        LivePreviewSettings.build(target_fps=30, idle_timeout_seconds=0),
    )

    capture = source._create_capture(LivePreviewSettings.build(target_fps=30))

    assert capture.isOpened()
    assert len(calls) == 1
    assert calls[0]["args"][0] == "rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101"
    assert calls[0]["args"][1] == getattr(__import__("cv2"), "CAP_FFMPEG")
    assert "rtsp_transport;tcp" in (calls[0]["ffmpeg_options"] or "")
    assert __import__("os").environ.get(env_key) == "previous;value"


def test_live_preview_manager_reuses_source_and_replaces_changed_url():
    manager = LivePreviewManager()
    settings = LivePreviewSettings.build(target_fps=45, idle_timeout_seconds=0)

    source_a = manager.get_source("elevator-1", "rtsp://camera/a", settings)
    source_b = manager.get_source("elevator-1", "rtsp://camera/a", settings)
    source_c = manager.get_source("elevator-1", "rtsp://camera/b", settings)

    assert source_a is source_b
    assert source_c is not source_a
    assert source_c.stream_url == "rtsp://camera/b"

    manager.stop_all()
    assert manager.get_status("elevator-1") is None


def test_live_preview_normalizers_keep_operator_preview_bounds():
    assert normalize_live_preview_target_fps(45) == 45
    assert normalize_live_preview_target_fps(999) == 60
    assert normalize_live_preview_target_fps("bad") == 45
    assert normalize_live_preview_max_width(10) == 320
    assert normalize_live_preview_max_width(9999) == 1920
    assert normalize_live_preview_quality(20) == 40
    assert normalize_live_preview_quality(100) == 95


def test_live_preview_source_caches_encoded_jpeg_by_marker_and_params():
    source = LivePreviewSource("elevator-1", "rtsp://camera/live")
    frame = np.full((16, 16, 3), fill_value=120, dtype=np.uint8)
    calls = []

    class FakeBuf:
        def __init__(self, payload: bytes):
            self._payload = payload

        def tobytes(self) -> bytes:
            return self._payload

    def fake_encode(img, *, max_width=None, quality=80):
        calls.append((max_width, quality))
        return FakeBuf(f"jpg:{len(calls)}:{max_width}:{quality}".encode("ascii")), {"width": 16, "height": 16, "quality": quality}

    first = source.get_encoded_jpeg(frame, 1, fake_encode, max_width=1280, quality=82)
    second = source.get_encoded_jpeg(frame, 1, fake_encode, max_width=1280, quality=82)
    third = source.get_encoded_jpeg(frame, 2, fake_encode, max_width=1280, quality=82)

    assert first == second
    assert third != first
    assert len(calls) == 2


def test_monitor_frame_preview_source_reuses_monitor_frames_and_preview_cache():
    from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor

    monitor = ElevatorMonitor(ElevatorConfig(elevator_id="elev-shared"))
    monitor._is_running = True
    frame = np.full((24, 32, 3), fill_value=90, dtype=np.uint8)
    monitor._handle_frame_success(frame)

    adapter = MonitorFramePreviewSource(monitor)
    received, marker = adapter.wait_for_frame(None, timeout_seconds=0.2)
    assert received is not None
    assert marker == 1

    calls = []

    class FakeBuf:
        def __init__(self, payload: bytes):
            self._payload = payload

        def tobytes(self) -> bytes:
            return self._payload

    def fake_encode(img, *, max_width=None, quality=80):
        calls.append((max_width, quality))
        return FakeBuf(b"shared-jpg"), {"width": 32, "height": 24, "quality": quality}

    assert adapter.get_encoded_jpeg(received, marker, fake_encode, max_width=1280, quality=80) == b"shared-jpg"
    assert adapter.get_encoded_jpeg(received, marker, fake_encode, max_width=1280, quality=80) == b"shared-jpg"
    assert len(calls) == 1


def test_elevator_service_get_live_preview_source_prefers_running_monitor(tmp_path):
    from backend.models.config import SystemConfig
    from backend.models.elevator import Elevator
    from backend.services.alarm_service import AlarmService
    from backend.services.database import DatabaseService
    from backend.services.elevator_service import ElevatorService

    db = DatabaseService(str(tmp_path / "elevator.db"))
    alarm_service = AlarmService(db)
    service = ElevatorService(db, alarm_service, system_config=SystemConfig())
    elev = Elevator(id="e1", name="一号梯", rtsp_url="rtsp://127.0.0.1:554/stream")
    service._elevators["e1"] = elev

    source_idle, _ = service.get_live_preview_source("e1")
    assert isinstance(source_idle, LivePreviewSource)

    class FakeRunningMonitor:
        elevator_id = "e1"
        config = type("Cfg", (), {"rtsp_url": elev.rtsp_url})()

        def is_running(self):
            return True

        def wait_for_preview_frame(self, last_marker=None, timeout_seconds=2.0, *, copy=False):
            return None, last_marker

    service._monitors["e1"] = FakeRunningMonitor()
    source_shared, _ = service.get_live_preview_source("e1")
    assert isinstance(source_shared, MonitorFramePreviewSource)
    assert source_shared.get_status()["shared_monitor_stream"] is True
    service.live_preview_manager.stop_all()
