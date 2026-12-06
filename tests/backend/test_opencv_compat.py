import os

import numpy as np

from backend.utils import opencv_compat


class FakeCapture:
    def __init__(self, *, opened=True, width=0, height=0):
        self.opened = opened
        self.width = width
        self.height = height
        self.set_calls = []
        self.released = False

    def isOpened(self):
        return self.opened

    def get(self, prop):
        if prop == opencv_compat.cv2.CAP_PROP_FRAME_WIDTH:
            return self.width
        if prop == opencv_compat.cv2.CAP_PROP_FRAME_HEIGHT:
            return self.height
        return 0

    def set(self, prop, value):
        self.set_calls.append((prop, value))
        return True

    def release(self):
        self.released = True


def test_rtsp_attempts_prefer_ffmpeg_tcp_and_udp_for_vendor_streams():
    attempts = opencv_compat.build_capture_attempts(
        "rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
        vendor_hint="hikvision",
    )

    assert len(attempts) == 2
    assert attempts[0].backend == getattr(opencv_compat.cv2, "CAP_FFMPEG")
    assert attempts[0].ffmpeg_options == "rtsp_transport;tcp"
    assert attempts[1].ffmpeg_options == "rtsp_transport;udp"


def test_create_video_capture_sets_open_params_and_restores_ffmpeg_env(monkeypatch):
    calls = []
    env_key = "OPENCV_FFMPEG_CAPTURE_OPTIONS"
    monkeypatch.setenv(env_key, "previous;value")

    def fake_video_capture(*args):
        calls.append(
            {
                "args": args,
                "ffmpeg_options": os.environ.get(env_key),
            }
        )
        return FakeCapture()

    monkeypatch.setattr(opencv_compat.cv2, "VideoCapture", fake_video_capture)
    settings = opencv_compat.CaptureSettings(
        open_timeout_msec=2500,
        read_timeout_msec=1200,
        buffer_size=1,
    )

    capture = opencv_compat.create_video_capture(
        "rtsp://127.0.0.1:8554/test",
        settings=settings,
        backend=getattr(opencv_compat.cv2, "CAP_FFMPEG"),
        ffmpeg_options="rtsp_transport;tcp",
    )

    assert capture.isOpened()
    assert calls[0]["args"][0] == "rtsp://127.0.0.1:8554/test"
    assert calls[0]["args"][1] == getattr(opencv_compat.cv2, "CAP_FFMPEG")
    params = calls[0]["args"][2]
    assert params[params.index(opencv_compat.cv2.CAP_PROP_OPEN_TIMEOUT_MSEC) + 1] == 2500
    assert params[params.index(opencv_compat.cv2.CAP_PROP_READ_TIMEOUT_MSEC) + 1] == 1200
    assert calls[0]["ffmpeg_options"] == "rtsp_transport;tcp"
    assert os.environ.get(env_key) == "previous;value"


def test_apply_capture_tuning_ignores_missing_or_rejected_properties(monkeypatch):
    capture = FakeCapture()
    settings = opencv_compat.CaptureSettings(
        open_timeout_msec=3000,
        read_timeout_msec=1000,
        buffer_size=2,
    )

    opencv_compat.apply_capture_tuning(capture, settings)

    props = [prop for prop, _value in capture.set_calls]
    assert opencv_compat.cv2.CAP_PROP_BUFFERSIZE in props
    assert opencv_compat.cv2.CAP_PROP_OPEN_TIMEOUT_MSEC in props
    assert opencv_compat.cv2.CAP_PROP_READ_TIMEOUT_MSEC in props


def test_read_capture_size_falls_back_to_frame_when_opencv5_reports_negative_properties():
    capture = FakeCapture(width=-1, height=-1)
    frame = np.zeros((72, 128, 3), dtype=np.uint8)

    assert opencv_compat.read_capture_size(capture, frame=frame) == (128, 72)


def test_load_onnx_net_temporarily_sets_classic_dnn_engine(monkeypatch):
    calls = []
    env_key = "OPENCV_FORCE_DNN_ENGINE"
    monkeypatch.setenv(env_key, "previous")

    def fake_read_net(path):
        calls.append((path, os.environ.get(env_key)))
        return object()

    monkeypatch.setattr(opencv_compat.cv2.dnn, "readNetFromONNX", fake_read_net)

    net = opencv_compat.load_onnx_net("model.onnx", engine="classic")

    assert net is not None
    assert calls == [("model.onnx", "1")]
    assert os.environ.get(env_key) == "previous"


def test_unicode_model_path_is_loaded_as_uint8_buffer(tmp_path, monkeypatch):
    model = tmp_path / "人体模型.onnx"
    model.write_bytes(b"model-test")
    captured = []
    monkeypatch.setattr(opencv_compat.cv2.dnn, "readNetFromONNX", lambda value: captured.append(value))
    opencv_compat.load_onnx_net(str(model))
    assert isinstance(captured[0], np.ndarray)
    assert captured[0].dtype == np.uint8
    assert captured[0].tobytes() == b"model-test"
