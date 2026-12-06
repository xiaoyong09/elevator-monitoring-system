"""AdaptiveDoorDetector 单元测试"""

import numpy as np
import pytest

from backend.core.door_detector import AdaptiveDoorDetector, DoorROI, DoorState


@pytest.fixture
def detector():
    return AdaptiveDoorDetector(
        variance_threshold=500.0,
        consecutive_frames=3,
    )


@pytest.fixture
def frame_size():
    return 270, 480, 3


def make_frame_with_door_gap(h, w, gap_x=200, gap_width=80, seed=0):
    """构造一张带门缝的帧，门缝区域使用随机噪声以产生高方差"""
    rng = np.random.default_rng(seed)
    frame = np.zeros((h, w, 3), dtype=np.uint8)
    frame[:, gap_x : gap_x + gap_width] = rng.integers(0, 256, (h, gap_width, 3), dtype=np.uint8)
    return frame


def test_door_closed_when_region_static(detector, frame_size):
    """门缝区域方差低时判定为关闭"""
    detector.set_roi(DoorROI(x=200, y=100, width=80, height=120))
    static = np.zeros(frame_size, dtype=np.uint8)

    for _ in range(3):
        is_open, _ = detector.detect(static)

    assert is_open is False


def test_door_open_when_region_varies(detector, frame_size):
    """门缝区域方差高时判定为打开"""
    detector.set_roi(DoorROI(x=200, y=100, width=80, height=120))

    for i in range(3):
        frame = make_frame_with_door_gap(
            frame_size[0], frame_size[1], gap_x=200 + i * 5, seed=i
        )
        is_open, variance = detector.detect(frame)

    assert is_open is True
    assert variance > detector.variance_threshold


def test_consecutive_frames_required(detector, frame_size):
    """需要连续多帧方差高才会判定为打开"""
    detector.set_roi(DoorROI(x=200, y=100, width=80, height=120))

    is_open_after_one = None
    for i in range(2):
        frame = make_frame_with_door_gap(
            frame_size[0], frame_size[1], gap_x=200 + i * 10, seed=i
        )
        is_open_after_one, _ = detector.detect(frame)

    # 连续 2 帧（小于 consecutive_frames=3）应仍为关闭
    assert is_open_after_one is False

    # 第 3 帧后应打开
    frame = make_frame_with_door_gap(frame_size[0], frame_size[1], gap_x=220, seed=2)
    is_open, _ = detector.detect(frame)
    assert is_open is True


def test_door_detector_exposes_transition_and_unknown_states(detector, frame_size):
    detector.set_roi(DoorROI(x=200, y=100, width=80, height=120))
    closed = np.zeros(frame_size, dtype=np.uint8)

    assert detector.detect_state(closed).state == DoorState.CLOSED
    opening = detector.detect_state(make_frame_with_door_gap(*frame_size[:2], gap_x=200, seed=11))
    assert opening.state == DoorState.OPENING

    detector.detect_state(make_frame_with_door_gap(*frame_size[:2], gap_x=205, seed=12))
    assert detector.detect_state(make_frame_with_door_gap(*frame_size[:2], gap_x=210, seed=13)).state == DoorState.OPEN

    closing = detector.detect_state(closed)
    assert closing.state == DoorState.CLOSING
    assert closing.is_open is True

    invalid = detector.detect_state(None)
    assert invalid.state == DoorState.UNKNOWN
    assert invalid.evidence_valid is False
