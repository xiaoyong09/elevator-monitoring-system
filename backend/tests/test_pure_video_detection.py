"""Video-only regression scenarios: false occupancy, freshness and recovery."""

import threading
import time

import numpy as np
import pytest

from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.core.door_detector import DoorDetection, DoorState
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.evidence_consensus import EvidenceConsensus
from backend.core.occupancy_detector import OccupancyConfig, OccupancyDetector
from backend.core.roi_manager import ROI
from backend.core.state_machine import ElevatorState, StateConfig, StateMachine
from backend.models.config import SystemConfig


def observation(state="person", captured=100.0, confidence=0.9, **overrides):
    return {"status": "inferred", "state": state, "confidence": confidence,
            "submitted_at": captured, "updated_at": captured, **overrides}


def score(state="person", captured=100.0):
    return {"state": state, "source": "ai_model", "ai": observation(state, captured)}


@pytest.fixture
def clock(monkeypatch):
    wall = [100.0]
    monkeypatch.setattr(time, "time", lambda: wall[0])
    return wall


def test_reflection_like_foreground_cannot_override_model_no_person(clock):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True))
    classic = {"state": "person", "detected": True, "confidence": 0.99}
    fused = monitor._fuse_occupancy_score(classic, observation("none"))
    assert fused["state"] == "none"
    assert not fused["detected"]
    assert fused["classic"]["state"] == "person"


@pytest.mark.parametrize("status", ["disabled", "unconfigured", "model_missing", "inference_error", "reset"])
def test_model_unavailable_never_falls_back_to_foreground_person(status, clock):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True))
    fused = monitor._fuse_occupancy_score({"state": "person"}, {"status": status})
    assert fused["state"] == "unknown"
    assert not fused["detected"]


@pytest.mark.parametrize("overrides", [
    {"submitted_at": None}, {"updated_at": None}, {"submitted_at": float("nan")},
    {"submitted_at": float("inf")}, {"submitted_at": 101, "updated_at": 101},
    {"submitted_at": 90}, {"submitted_at": 99, "updated_at": 98},
])
def test_invalid_or_old_source_image_cannot_confirm_person(overrides, clock):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True))
    fused = monitor._fuse_occupancy_score({"state": "person"}, observation(**overrides))
    assert fused["state"] == "unknown"


def test_model_finds_person_without_an_empty_background(clock):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True, ai_vision_trigger_mode="candidate"))
    assert monitor.config.to_ai_vision_config().trigger_mode == "always"
    fused = monitor._fuse_occupancy_score({"state": "unknown", "reason": "baseline_empty_not_verified"}, observation())
    assert fused["state"] == "person"


def test_cached_result_cannot_count_as_many_independent_observations(clock):
    consensus = EvidenceConsensus()
    for _ in range(100):
        result = consensus.update(score())
    assert result["sample_count"] == 1
    assert not result["confirmed"]
    clock[0] = 104
    assert consensus.update(score())["state"] == "unavailable"


def test_distinct_images_still_need_elapsed_review_time(clock):
    consensus = EvidenceConsensus()
    for instant in (100.0, 100.01, 100.02):
        clock[0] = instant
        result = consensus.update(score(captured=instant))
    assert not result["confirmed"]
    assert result["sample_count"] == 3


def test_sustained_model_person_then_empty_requires_new_confirmation(clock):
    consensus = EvidenceConsensus()
    for instant in range(100, 109):
        clock[0] = instant
        result = consensus.update(score(captured=instant))
    assert result["confirmed"]
    for instant in range(109, 112):
        clock[0] = instant
        result = consensus.update(score("none", instant))
        assert not result["confirmed"]
    assert result.get('held')
    clock[0] += 1
    result = consensus.update(score('none', clock[0]))
    assert result["empty_confirmed"]
    clock[0] = 112
    assert not consensus.update(score(captured=112))["confirmed"]


def test_observation_gap_requires_new_review_window(clock):
    consensus = EvidenceConsensus()
    for instant in range(100, 109):
        clock[0] = instant
        consensus.update(score(captured=instant))
    clock[0] = 120
    recovered = consensus.update(score(captured=120))
    assert recovered["sample_count"] == 1
    assert not recovered["confirmed"]


def test_low_confidence_person_is_uncertain_instead_of_empty(clock):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True))
    fused = monitor._fuse_occupancy_score({"state": "none"}, observation(confidence=0.4))
    assert fused["state"] == "uncertain"


def test_open_close_does_not_verify_empty_background_with_person_present():
    detector = OccupancyDetector(config=OccupancyConfig(baseline_settle_seconds=0, baseline_sample_count=2))
    roi = ROI(id="cabin", name="cabin", type="detection", x=0, y=0, width=32, height=32)
    frame = np.full((32, 32, 3), 100, dtype=np.uint8)
    detector.observe_door_state("open")
    detector.observe_door_state("closed")
    for _ in range(10):
        result = detector.update(frame, roi, empty_verified=False)
    assert result["state"] == "unknown"
    assert not detector.get_baseline_status()["verified"]


def test_uncertain_evidence_pauses_then_clears_trap_candidate():
    machine = StateMachine("occlusion", StateConfig(consecutive_frames=1, suspect_threshold=5))
    machine.process_frame(False, False, True, occupancy_state="person")
    machine.context.trap_timer = 4
    machine.process_frame(False, False, False, occupancy_state="uncertain", delta_seconds=2)
    assert machine.context.state == ElevatorState.SUSPECT
    assert machine.context.trap_timer == 4
    machine.process_frame(False, False, True, occupancy_state="person", delta_seconds=0.5)
    assert machine.context.trap_timer == 4.5
    machine.process_frame(False, False, False, occupancy_state="uncertain", delta_seconds=16)
    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.trap_timer == 0


def test_monitor_empty_cabin_never_alarms_and_persistent_person_can_alarm(monkeypatch, clock):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True, door_consecutive_frames=1, suspect_threshold=5))
    monitor.set_detection_roi(0, 0, 32, 32)
    monitor.set_door_roi(32, 0, 16, 32)
    monkeypatch.setattr(monitor, "_get_elapsed_state_seconds", lambda: 1.0)
    monkeypatch.setattr(monitor.door_detector, "detect_state", lambda frame: DoorDetection(DoorState.CLOSED, 0))
    monkeypatch.setattr(monitor.motion_detector, "detect", lambda frame: (False, {}))
    monkeypatch.setattr(monitor.occupancy_detector, "update", lambda *args, **kwargs: {"state": "person", "confidence": 0.99})
    current_state = ["none"]
    monkeypatch.setattr(monitor.ai_vision_detector, "update", lambda *args, **kwargs: observation(current_state[0], clock[0]))
    alarms = []
    monitor.register_callback("on_alarm", lambda *args, **kwargs: alarms.append(kwargs))
    frame = np.full((48, 64, 3), 100, dtype=np.uint8)
    for instant in range(100, 220):
        clock[0] = instant
        monitor._process_frame(frame)
    assert not alarms
    assert monitor.state_machine.context.state == ElevatorState.IDLE
    current_state[0] = "person"
    for instant in range(220, 240):
        clock[0] = instant
        monitor._process_frame(frame)
    assert len(alarms) == 1
    assert monitor.state_machine.context.state == ElevatorState.ALARM


def test_inflight_inference_before_reset_cannot_publish_after_reset(monkeypatch):
    detector = AIVisionDetector(AIVisionConfig(enabled=True, model_path="unused.onnx"))
    started, finish = threading.Event(), threading.Event()

    def infer(_frame):
        started.set()
        assert finish.wait(2)
        return []

    monkeypatch.setattr(detector, "_infer", infer)
    detector._queue.put({"crop": np.zeros((16, 16, 3), dtype=np.uint8),
                         "submitted_at": time.time(), "generation": detector._generation})
    detector._ensure_worker()
    try:
        assert started.wait(2)
        detector.reset()
        finish.set()
        detector._stop_event.set()
        detector._worker.join(2)
        assert detector.get_latest_result()["status"] == "reset"
    finally:
        finish.set()
        detector.close()


def test_legacy_candidate_configuration_migrates_to_periodic_person_detection():
    config = SystemConfig.from_dict({"ai_vision_trigger_mode": "candidate"})
    assert config.ai_vision_trigger_mode == "always"


def test_fully_masked_cabin_cannot_be_treated_as_empty(tmp_path):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"test-placeholder")
    detector = AIVisionDetector(AIVisionConfig(enabled=True, model_path=str(model)))
    frame = np.full((32, 32, 3), 100, dtype=np.uint8)
    roi = ROI(id="cabin", name="cabin", type="detection", x=0, y=0, width=32, height=32)
    result = detector.update(frame, roi, mask=np.zeros((32, 32), dtype=np.uint8))
    assert result["status"] == "skipped"
    assert result["state"] == "unknown"
    assert detector._worker is None


def test_changing_cabin_roi_clears_confirmation_and_trap_timer(clock):
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.evidence_consensus.update(score())
    monitor.state_machine.context.trap_timer = 80
    monitor.set_detection_roi(0, 0, 32, 32)
    assert monitor.state_machine.context.trap_timer == 0
    assert monitor.state_machine.context.occupancy_reconfirmation_required
    assert monitor.evidence_consensus.update(score())["sample_count"] == 1


def test_monitor_reset_clears_person_consensus(clock):
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.evidence_consensus.update(score())
    monitor.reset()
    assert monitor.evidence_consensus.update(score())["sample_count"] == 1
