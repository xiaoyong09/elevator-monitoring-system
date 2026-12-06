from types import SimpleNamespace

from backend.models.elevator import Elevator
from backend.services.stream_probe_service import StreamProbeService


class FakeCapture:
    def __init__(self, *, opened=True, read_ok=True, frame=None):
        self.opened = opened
        self.read_ok = read_ok
        self.frame = frame
        self.released = False

    def isOpened(self):
        return self.opened

    def read(self):
        return self.read_ok, self.frame

    def release(self):
        self.released = True


def test_stream_probe_service_reports_first_frame_without_starting_monitor():
    fake_frame = SimpleNamespace(shape=(720, 1280, 3))
    captures = []

    def capture_factory(url):
        captures.append((url, FakeCapture(frame=fake_frame)))
        return captures[-1][1]

    probe = StreamProbeService(capture_factory=capture_factory, clock=lambda: 10.0)
    elevator = Elevator(
        id="pilot-a",
        name="2栋1单元",
        rtsp_url="rtsp://admin:secret@192.168.1.64:554/Streaming/Channels/101",
    )

    result = probe.probe(elevator, timeout_seconds=0.5)

    assert captures[0][0] == elevator.rtsp_url
    assert captures[0][1].released is True
    assert result == {
        "elevator_id": "pilot-a",
        "elevator_name": "2栋1单元",
        "status": "first_frame_ok",
        "supported": True,
        "connected": True,
        "first_frame_available": True,
        "elapsed_ms": 0,
        "frame_width": 1280,
        "frame_height": 720,
        "summary": "已取得首帧",
        "next_action": "可进入下一阶段取流迁移评估",
    }


def test_stream_probe_service_rejects_vendor_cloud_address_without_opening_capture():
    calls = []
    probe = StreamProbeService(capture_factory=lambda url: calls.append(url))
    elevator = Elevator(
        id="ezviz-a",
        name="萤石云通道",
        rtsp_url="ezopen://open.ys7.com/ABCDEF/1.live",
    )

    result = probe.probe(elevator, timeout_seconds=0.5)

    assert calls == []
    assert result["status"] == "unsupported_scheme"
    assert result["supported"] is False
    assert result["summary"] == "当前地址不是本机可直连的视频流"
    assert result["next_action"] == "先改为摄像头可直连的视频流地址"
