from datetime import datetime, timedelta

import numpy as np

from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.models.alarm import AlarmType, create_trap_alarm
from backend.models.elevator import Elevator
from backend.services.validation_workbench_service import ValidationWorkbenchService


def test_motion_regions_are_fused_with_required_active_count():
    monitor = ElevatorMonitor(ElevatorConfig(motion_region_min_active_count=2))
    monitor.add_motion_roi(0, 0, 16, 16, "left")
    monitor.add_motion_roi(16, 0, 16, 16, "right")

    class FakeDetector:
        def __init__(self, running):
            self.running = running

        def detect(self, _frame):
            return self.running, {"flow_mag": 0.8 if self.running else 0.0, "confidence": 0.9}

    ids = [roi.id for roi in monitor.roi_manager.get_motion_rois()]
    monitor._motion_region_detectors = {ids[0]: FakeDetector(True), ids[1]: FakeDetector(False)}
    result = monitor._detect_motion_regions(np.zeros((24, 40, 3), dtype=np.uint8))

    assert result["configured"] is True
    assert result["active_count"] == 1
    assert result["required_active_count"] == 2
    assert result["is_running"] is False


def test_event_recording_keeps_sampled_pre_event_frames():
    monitor = ElevatorMonitor(ElevatorConfig(event_recording_pre_seconds=5, event_recording_fps=10))
    monitor._handle_frame_success(np.zeros((16, 16, 3), dtype=np.uint8))
    monitor._last_event_recorded_at = datetime.now() - timedelta(seconds=1)
    monitor._handle_frame_success(np.ones((16, 16, 3), dtype=np.uint8))

    frames = monitor.get_event_recording_frames(datetime.now() + timedelta(seconds=1))

    assert len(frames) >= 2
    assert all(item["frame"].shape == (16, 16, 3) for item in frames)


def test_reviewed_alarm_feedback_is_saved_as_labelled_sample(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    alarm = create_trap_alarm(Elevator(id="e-1", name="E1"))
    payload = service.record_alarm_feedback(
        "field-feedback",
        alarm,
        expected=False,
        reviewer="operator",
        notes="normal passenger exit",
    )

    sample = payload["manifest"]["samples"][0]
    assert sample["alarm_type"] == AlarmType.TRAP.value
    assert sample["expected"] is False
    assert sample["predicted"] is True
    assert sample["review_status"] == "excluded"
    assert sample["reviewer"] == "operator"
