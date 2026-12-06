import numpy as np

from backend.core.occupancy_detector import OccupancyConfig, OccupancyDetector
from backend.core.roi_manager import ROI


def test_baseline_requires_open_close_lifecycle_before_use():
    detector = OccupancyDetector(
        config=OccupancyConfig(baseline_settle_seconds=0.0, baseline_sample_count=2)
    )
    roi = ROI(id="detection", name="detection", type="detection", x=0, y=0, width=80, height=120)
    frame = np.zeros((120, 80, 3), dtype=np.uint8)

    detector.observe_door_state("closed", evidence_valid=True)
    assert detector.update(frame, roi, empty_verified=True)["state"] == "unknown"
    assert detector.get_baseline_status()["verified"] is False

    detector.observe_door_state("open", evidence_valid=True)
    detector.observe_door_state("closed", evidence_valid=True, delta_seconds=1.0)
    assert detector.update(frame, roi, empty_verified=True)["state"] == "unknown"
    verified = detector.update(frame, roi, empty_verified=True)

    assert verified["state"] == "none"
    assert verified["reason"] == "baseline_verified_after_open_close"
    assert detector.get_baseline_status()["verified"] is True
