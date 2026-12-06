import numpy as np

from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor


def test_missing_door_roi_pauses_state_evidence():
    monitor = ElevatorMonitor(ElevatorConfig(elevator_id="p0"))
    monitor._process_frame(np.zeros((120, 160, 3), dtype=np.uint8))

    stats = monitor.get_latest_stats()
    assert stats["door"]["state"] == "unknown"
    assert stats["door"]["evidence_valid"] is False
    assert stats["state"]["evidence_paused"] is True


def test_configured_doorway_only_suppresses_active_crossing():
    monitor = ElevatorMonitor(ElevatorConfig(elevator_id="p0"))
    occupancy = {"state": "person", "confidence": 0.9}
    motion = {"flow_mag": 1.0, "confidence": 1.0}

    quiet = {"configured": True, "valid": True, "active": False}
    active = {"configured": True, "valid": True, "active": True}

    assert monitor._should_suppress_door_block(
        is_door_open=True,
        occupancy_score=occupancy,
        motion_stats=motion,
        doorway_stats=quiet,
    ) is False
    assert monitor._should_suppress_door_block(
        is_door_open=True,
        occupancy_score=occupancy,
        motion_stats=motion,
        doorway_stats=active,
    ) is True


def test_doorway_requires_stationary_target_after_reference_frame():
    monitor = ElevatorMonitor(ElevatorConfig(elevator_id="p0"))
    monitor.set_doorway_roi(10, 10, 20, 20)
    empty = np.zeros((48, 48, 3), dtype=np.uint8)
    occupied = empty.copy()
    occupied[14:28, 14:28] = 255
    monitor.capture_empty_doorway([empty] * 4)

    reference = monitor._detect_doorway_activity(empty, is_door_open=True, delta_seconds=1.0)
    moving_target = monitor._detect_doorway_activity(occupied, is_door_open=True, delta_seconds=1.0)
    stationary_target = monitor._detect_doorway_activity(occupied, is_door_open=True, delta_seconds=1.0)

    assert reference["stationary_target"] is False
    assert moving_target["active"] is True
    assert stationary_target["stationary_target"] is True
    assert stationary_target["target_ratio"] > 0.02
