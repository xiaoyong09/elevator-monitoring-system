import numpy as np
import pytest

from scripts.check_smoking_stream import inspect_stream


class FakeCapture:
    def __init__(self, frames):
        self.frames = iter(frames)
        self.opened = True
        self.released = False

    def isOpened(self):
        return self.opened

    def read(self):
        try:
            return True, next(self.frames)
        except StopIteration:
            return False, None

    def release(self):
        self.released = True


def test_stream_report_records_resolution_without_saving_url_or_credentials(monkeypatch):
    frame = np.full((720, 1280, 3), 90, np.uint8)
    capture = FakeCapture([frame.copy() for _ in range(12)])
    monkeypatch.setattr('scripts.check_smoking_stream.cv2.VideoCapture', lambda *args: capture)
    result = inspect_stream('rtsp://operator:secret@example.test/live', profile='main', samples=10)
    assert result['input_gate'] == 'resolution_supported_for_experiment'
    assert result['profile_declared_by_operator'] == 'main'
    assert result['url_or_credentials_saved'] is False
    assert 'secret' not in str(result)
    assert capture.released


def test_low_resolution_stream_is_rejected_by_input_gate(monkeypatch):
    capture = FakeCapture([np.full((288, 352, 3), 90, np.uint8) for _ in range(10)])
    monkeypatch.setattr('scripts.check_smoking_stream.cv2.VideoCapture', lambda *args: capture)
    result = inspect_stream('rtsp://example.test/live', samples=10)
    assert result['input_gate'] == 'source_resolution_insufficient'


@pytest.mark.parametrize('url', ['https://example.test/video', '', 'camera.local/live'])
def test_stream_inspector_accepts_only_rtsp_urls(url):
    with pytest.raises(ValueError, match='RTSP/RTSPS'):
        inspect_stream(url, samples=10)
