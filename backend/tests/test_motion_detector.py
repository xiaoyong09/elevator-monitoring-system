"""MotionDetector 单元测试"""

import numpy as np
import pytest

from backend.core.motion_detector import MotionConfig, MotionDetector


@pytest.fixture
def frame_size():
    return 270, 480, 3


def test_no_motion(frame_size):
    """无运动时 flow_mag 接近 0，不触发运行状态"""
    det = MotionDetector(MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1))
    f1 = np.random.randint(0, 30, frame_size, dtype=np.uint8)
    f2 = f1.copy()

    det.detect(f1)
    running, stats = det.detect(f2)

    assert stats["flow_mag"] < 0.1
    assert stats["diff_ratio"] < 0.1
    assert running is False


def test_running_state_triggered(frame_size):
    """存在明显运动时触发运行状态"""
    det = MotionDetector(MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1))
    f1 = np.random.randint(0, 30, frame_size, dtype=np.uint8)
    f2 = f1.copy()
    f2[:, 200:300] = np.random.randint(80, 120, (frame_size[0], 100, 3), dtype=np.uint8)

    det.detect(f1)
    running, stats = det.detect(f2)

    assert stats["flow_mag"] > 0.5
    assert running is True


def test_mask_filters_motion_outside_roi(frame_size):
    """运动发生在 mask 外时不应触发运行状态"""
    mask = np.zeros((frame_size[0], frame_size[1]), dtype=np.uint8)
    mask[:, :160] = 255  # 只保留左侧

    det = MotionDetector(
        MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1),
        mask=mask,
    )
    f1 = np.random.randint(0, 30, frame_size, dtype=np.uint8)
    f2 = f1.copy()
    f2[:, 320:420] = np.random.randint(80, 120, (frame_size[0], 100, 3), dtype=np.uint8)

    det.detect(f1)
    running, stats = det.detect(f2)

    assert stats["flow_mag"] < 0.1
    assert running is False


def test_mask_keeps_motion_inside_roi(frame_size):
    """运动发生在 mask 内时应触发运行状态"""
    mask = np.zeros((frame_size[0], frame_size[1]), dtype=np.uint8)
    mask[:, 160:320] = 255

    det = MotionDetector(
        MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1),
        mask=mask,
    )
    f1 = np.random.randint(0, 30, frame_size, dtype=np.uint8)
    f2 = f1.copy()
    f2[:, 180:300] = np.random.randint(80, 120, (frame_size[0], 120, 3), dtype=np.uint8)

    det.detect(f1)
    running, stats = det.detect(f2)

    assert stats["flow_mag"] > 0.5
    assert running is True


def test_light_change_not_running(frame_size):
    """纯光照变化（diff 高但光流低）不应触发运行状态"""
    det = MotionDetector(MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1))
    f1 = np.random.randint(0, 30, frame_size, dtype=np.uint8)
    f2 = (f1.astype(np.int16) + 40).clip(0, 255).astype(np.uint8)

    det.detect(f1)
    running, stats = det.detect(f2)

    assert stats["is_light_change"] is True
    assert running is False


def test_reset_clears_state(frame_size):
    """reset 后检测器状态应清空"""
    det = MotionDetector(MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1))
    f1 = np.random.randint(0, 30, frame_size, dtype=np.uint8)

    det.detect(f1)
    det.reset()

    assert det._prev_gray is None
    assert det._background is None
    assert len(det._flow_history) == 0


def test_1080p_downscaled_optical_flow_respects_mask():
    """1080p 下缩放光流应正常检测掩码内运动并忽略掩码外运动"""
    h, w = 1080, 1920
    mask = np.zeros((h, w), dtype=np.uint8)
    mask[:, :640] = 255

    det = MotionDetector(MotionConfig(flow_threshold=0.5, diff_threshold_ratio=0.1), mask=mask)
    rng = np.random.default_rng(42)
    f1 = rng.integers(10, 40, (h, w, 3), dtype=np.uint8)
    f2 = f1.copy()
    f2[:, 1000:1500] = rng.integers(120, 200, (h, 500, 3), dtype=np.uint8)

    det.detect(f1)
    running_outside, stats_outside = det.detect(f2)
    assert running_outside is False
    assert stats_outside["flow_mag"] < 0.2

    f3 = f2.copy()
    f3[:, 100:500] = rng.integers(120, 200, (h, 400, 3), dtype=np.uint8)
    running_inside, stats_inside = det.detect(f3)
    assert stats_inside["flow_mag"] > 0.5
    assert running_inside is True
