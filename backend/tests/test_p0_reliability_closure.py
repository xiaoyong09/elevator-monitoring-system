"""Regression coverage for P0 safety reliability boundaries."""

from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.evidence_consensus import EvidenceConsensus
from backend.core.state_machine import ElevatorState, StateConfig, StateMachine
import numpy as np
import time


def test_raw_person_state_cannot_bypass_temporal_consensus():
    machine = StateMachine("consensus-gate", StateConfig(consecutive_frames=1))

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="person",
        door_state="closed",
    )

    assert machine.context.state == ElevatorState.IDLE


def test_invalid_video_evidence_resets_door_cycle_and_pauses_its_clock():
    machine = StateMachine(
        "cycle-evidence-gate",
        StateConfig(consecutive_frames=1, door_cycle_count_threshold=1),
    )
    events = []
    machine.register_callback("on_door_cycle", lambda _context, **kwargs: events.append(kwargs))

    machine.process_frame(False, False, False, door_state="closed", evidence_valid=True)
    for door_state in ("opening", "open", "closing", "closed"):
        machine.process_frame(
            door_state in {"open", "closing"},
            False,
            False,
            door_state=door_state,
            evidence_valid=False,
            door_cycle_evidence_valid=False,
        )

    assert events == []
    assert machine.get_status()["door_cycle_phase"] == "unknown"

    for door_state in ("closed", "opening", "open", "closing", "closed"):
        machine.process_frame(
            door_state in {"open", "closing"},
            False,
            False,
            door_state=door_state,
            evidence_valid=door_state in {"open", "closed"},
            door_cycle_evidence_valid=True,
        )

    assert len(events) == 1


def test_live_blackout_immediately_clears_people_consensus():
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor._is_running = True
    consensus = monitor.evidence_consensus
    instant = time.time()
    person = {"state": "person", "source": "ai_model", "ai": {
        "status": "inferred", "submitted_at": instant, "updated_at": instant,
    }}
    consensus.update(person)
    consensus.update(person)

    health = monitor._assess_scene_health(np.zeros((24, 24, 3), dtype=np.uint8))
    paused = consensus.update(person, evidence_valid=health["level"] != "unavailable")
    recovered = consensus.update(person)

    assert health["level"] == "unavailable"
    assert paused["state"] == "unavailable"
    assert recovered["state"] == "observing"


def test_recovery_requires_fresh_confirmed_people_evidence_after_video_outage():
    machine = StateMachine("reconfirmation", StateConfig(consecutive_frames=1, suspect_threshold=5))
    machine.process_frame(False, False, True, occupancy_state="person", door_state="closed")
    machine.context.trap_timer = 4.0

    machine.process_frame(
        False,
        False,
        False,
        occupancy_state="unknown",
        door_state="unknown",
        evidence_valid=False,
        occupancy_evidence_valid=False,
        door_cycle_evidence_valid=False,
        delta_seconds=20.0,
    )
    machine.process_frame(
        False,
        False,
        False,
        occupancy_state="uncertain",
        door_state="closed",
        evidence_valid=True,
        occupancy_evidence_valid=True,
        door_cycle_evidence_valid=True,
        delta_seconds=5.0,
    )

    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.trap_timer == 0.0
    assert machine.context.occupancy_reconfirmation_required is True

    machine.process_frame(
        False,
        False,
        True,
        occupancy_state="person",
        door_state="closed",
        evidence_valid=True,
        occupancy_evidence_valid=True,
        door_cycle_evidence_valid=True,
    )
    assert machine.context.state == ElevatorState.SUSPECT
    assert machine.context.occupancy_reconfirmation_required is False


def test_expired_ai_result_cannot_upgrade_classic_empty_occupancy():
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True, ai_result_max_age_seconds=1.0))
    result = monitor._fuse_occupancy_score(
        {"state": "none", "detected": False, "confidence": 0.0, "features": {}},
        {
            "status": "inferred",
            "state": "person",
            "confidence": 0.99,
            "updated_at": time.time() - 10.0,
            "submitted_at": time.time() - 11.0,
        },
    )

    assert result["state"] == "unknown"
    assert result["features"]["ai_review"]["fresh"] is False


def test_live_degraded_frame_pauses_all_safety_evidence(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor._is_running = True
    captured = {}
    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 700.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(monitor.motion_detector, "detect", lambda _frame: (False, {}))
    monkeypatch.setattr(
        monitor,
        "_score_people",
        lambda _frame, delta_seconds=1.0: {"state": "none", "detected": False, "confidence": 0.0},
    )
    monkeypatch.setattr(monitor, "_process_state_frame", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(monitor, "_publish_evidence_paused_stats", lambda *_args: None)
    frame = np.full((48, 64, 3), 10, dtype=np.uint8)
    frame[0, 0] = 40

    monitor._process_frame(frame)

    assert captured["evidence_valid"] is False
    assert captured["occupancy_evidence_valid"] is False
    assert captured["door_cycle_evidence_valid"] is False
