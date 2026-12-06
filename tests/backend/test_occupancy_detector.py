import sys
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.core.occupancy_detector import OccupancyDetector, OccupancyState  # noqa: E402
from backend.core.roi_manager import ROI  # noqa: E402


def make_roi(x=0, y=0, width=80, height=80):
    return ROI(
        id="detection",
        name="Detection",
        type="detection",
        x=x,
        y=y,
        width=width,
        height=height,
    )


def test_empty_cabin_matching_baseline_returns_none():
    detector = OccupancyDetector()
    roi = make_roi()
    frame = np.full((80, 80, 3), fill_value=40, dtype=np.uint8)

    detector.update(frame, roi, delta_seconds=1.0, empty_verified=True)
    result = detector.update(frame.copy(), roi, delta_seconds=5.0)

    assert result["state"] == OccupancyState.NONE.value
    assert result["detected"] is False
    assert result["features"]["foreground_ratio"] == 0.0


def test_static_added_foreground_stays_uncertain_not_person():
    detector = OccupancyDetector()
    roi = make_roi()
    baseline = np.full((80, 80, 3), fill_value=40, dtype=np.uint8)
    object_frame = baseline.copy()
    cv2.rectangle(object_frame, (28, 52), (55, 70), (210, 210, 210), -1)

    detector.update(baseline, roi, delta_seconds=1.0, empty_verified=True)
    detector.update(object_frame, roi, delta_seconds=1.0)
    result = detector.update(object_frame, roi, delta_seconds=5.0)

    assert result["state"] == OccupancyState.UNCERTAIN.value
    assert result["detected"] is False
    assert result["features"]["foreground_ratio"] > 0.03
    assert result["features"]["person_like"] is False


def test_tall_human_like_foreground_returns_person():
    detector = OccupancyDetector(person_confirm_seconds=1.0)
    roi = make_roi()
    baseline = np.full((80, 80, 3), fill_value=40, dtype=np.uint8)
    person_frame = baseline.copy()
    cv2.rectangle(person_frame, (32, 12), (48, 70), (220, 220, 220), -1)
    cv2.circle(person_frame, (40, 10), 7, (220, 220, 220), -1)

    detector.update(baseline, roi, delta_seconds=1.0, empty_verified=True)
    detector.update(person_frame, roi, delta_seconds=0.6)
    result = detector.update(person_frame, roi, delta_seconds=0.6)

    assert result["state"] == OccupancyState.PERSON.value
    assert result["detected"] is True
    assert result["features"]["person_like"] is True


def test_masked_foreground_change_is_ignored():
    detector = OccupancyDetector()
    roi = make_roi()
    baseline = np.full((80, 80, 3), fill_value=40, dtype=np.uint8)
    changed = baseline.copy()
    cv2.rectangle(changed, (10, 10), (70, 70), (240, 240, 240), -1)
    mask = np.ones((80, 80), dtype=np.uint8) * 255
    mask[0:80, 0:80] = 0

    detector.update(baseline, roi, mask=mask, delta_seconds=1.0)
    result = detector.update(changed, roi, mask=mask, delta_seconds=5.0)

    assert result["state"] == OccupancyState.NONE.value
    assert result["detected"] is False
    assert result["features"]["valid_area"] == 0
