"""Reproduce field failures without extending image freshness or inventing people."""
import json
import time
from types import SimpleNamespace

import numpy as np
import pytest

from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.core.door_detector import DoorDetection, DoorState
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.evidence_consensus import EvidenceConsensus
from backend.core.state_machine import ElevatorState, StateConfig, StateMachine
from scripts.pilot_telemetry import sample_monitor


def candidate():
    machine = StateMachine("field", StateConfig(consecutive_frames=1))
    machine.process_frame(False, False, True, door_state="closed", occupancy_state="person")
    machine.context.trap_timer = 53.0
    return machine


def test_short_model_gap_pauses_then_reconfirmation_resumes_saved_time():
    machine = candidate()
    machine.process_frame(False, False, False, door_state="closed", occupancy_state="unknown",
                          occupancy_evidence_valid=False, occupancy_recovery_allowed=True, delta_seconds=4)
    for _ in range(8):
        machine.process_frame(False, False, False, door_state="closed", occupancy_state="uncertain")
        assert machine.context.trap_timer == 53
        assert machine.context.occupancy_recovery_pending
    machine.process_frame(False, False, True, door_state="closed", occupancy_state="person")
    assert not machine.context.occupancy_recovery_pending
    assert machine.context.trap_timer == 53
    for _ in range(37):
        machine.process_frame(False, False, True, door_state="closed", occupancy_state="person")
    assert machine.context.state == ElevatorState.ALARM
    assert machine.context.trap_timer == 90


@pytest.mark.parametrize("termination", ["empty", "door_open", "moving", "timeout", "hard_failure"])
def test_short_recovery_never_carries_candidate_across_invalidating_evidence(termination):
    machine = candidate()
    machine.process_frame(False, False, False, door_state="closed", occupancy_state="unknown",
                          occupancy_evidence_valid=False, occupancy_recovery_allowed=True)
    kwargs = dict(is_door_open=False, is_moving=False, has_people=False, door_state="closed", occupancy_state="uncertain")
    if termination == "empty":
        kwargs["occupancy_state"] = "none"
    elif termination == "door_open":
        kwargs.update(is_door_open=True, door_state="open")
    elif termination == "moving":
        kwargs["is_moving"] = True
    elif termination == "timeout":
        kwargs["delta_seconds"] = 16
    else:
        kwargs.update(occupancy_evidence_valid=False, occupancy_recovery_allowed=False)
    machine.process_frame(**kwargs)
    assert machine.context.trap_timer == 0
    assert not machine.context.occupancy_recovery_pending


def test_no_candidate_cannot_be_created_by_recovery_flag():
    machine = StateMachine("empty", StateConfig(consecutive_frames=1))
    for _ in range(120):
        machine.process_frame(False, False, False, door_state="closed", occupancy_state="unknown",
                              occupancy_evidence_valid=False, occupancy_recovery_allowed=True)
    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.trap_timer == 0


def test_closing_phase_survives_four_frames_and_records_six_complete_cycles():
    machine = StateMachine("cycle", StateConfig(consecutive_frames=1, door_cycle_count_threshold=3))
    events = []
    machine.register_callback("on_door_cycle", lambda ctx, **kw: events.append(kw))
    sequence = ["closed"] + [s for _ in range(6) for s in
                            ["opening", "opening", "open", "open", "closing", "closing", "closing", "closing", "closed", "closed"]]
    for state in sequence:
        machine.process_frame(state in {"open", "closing"}, False, False, door_state=state,
                              evidence_valid=state in {"open", "closed"}, door_cycle_evidence_valid=True,
                              delta_seconds=.5)
    assert len(machine._door_open_events) == 6
    assert machine.get_status()["door_cycle_completed_count"] == 6
    assert len(events) == 1
    assert events[0]["cycle_count"] == 3


def test_cross_class_box_cannot_suppress_person_and_views_do_not_double_count():
    detector = AIVisionDetector(AIVisionConfig(confidence_threshold=.35))
    shared_box = dict(x=10, y=10, width=30, height=60)
    selected = detector._suppress_duplicates([
        dict(class_id=0, confidence=.8, box=shared_box),
        dict(class_id=0, confidence=.7, box=shared_box),
        dict(class_id=1, confidence=.9, box=shared_box),
    ])
    assert len(selected) == 2
    assert {item["class_id"] for item in selected} == {0, 1}


def test_letterbox_restores_coordinates_and_discards_padding_only_detections(monkeypatch):
    detector = AIVisionDetector()
    fake = SimpleNamespace(setInput=lambda value: None, forward=lambda: None)
    monkeypatch.setattr(detector, "_parse_yolo_output", lambda *a, **k: [
        {"class_id": 0, "confidence": .9, "box": {"x": 100, "y": 210, "width": 200, "height": 100}},
        {"class_id": 0, "confidence": .8, "box": {"x": 10, "y": 10, "width": 20, "height": 20}},
    ])
    result = detector._infer_letterbox_view(fake, np.zeros((160, 320, 3), np.uint8), 640)
    assert len(result) == 1
    assert result[0]["box"] == {"x": 50, "y": 25, "width": 100, "height": 50}


def test_monitor_long_processing_interval_does_not_credit_unobserved_time(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True, door_consecutive_frames=1))
    monitor.set_detection_roi(0, 0, 32, 32)
    monitor.set_door_roi(32, 0, 16, 32)
    machine = monitor.state_machine
    machine.context.state = ElevatorState.SUSPECT
    machine.context.trap_timer = 53
    monkeypatch.setattr(monitor, "_get_elapsed_state_seconds", lambda: 4)
    monkeypatch.setattr(monitor.door_detector, "detect_state", lambda _: DoorDetection(DoorState.CLOSED, 10))
    monkeypatch.setattr(monitor.motion_detector, "detect", lambda _: (False, {}))
    stamp = time.time()
    monkeypatch.setattr(monitor, "_score_people", lambda *a, **k: {
        "state": "person", "source": "ai_model", "ai": {"status": "inferred", "submitted_at": stamp,
        "updated_at": stamp, "state": "person", "confidence": .9}})
    monitor._process_frame(np.full((48, 64, 3), 100, np.uint8))
    assert machine.context.trap_timer == 53
    assert machine.context.occupancy_recovery_pending


def test_repeated_processing_stall_no_longer_prevents_ninety_second_alarm(monkeypatch):
    wall = [1000.0]
    monkeypatch.setattr(time, "time", lambda: wall[0])
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True, door_consecutive_frames=1))
    monitor.set_detection_roi(0, 0, 32, 32)
    monitor.set_door_roi(32, 0, 16, 32)
    delta = [1.0]
    monkeypatch.setattr(monitor, "_get_elapsed_state_seconds", lambda: delta[0])
    monkeypatch.setattr(monitor.door_detector, "detect_state", lambda _: DoorDetection(DoorState.CLOSED, 10))
    monkeypatch.setattr(monitor.motion_detector, "detect", lambda _: (False, {}))
    monkeypatch.setattr(monitor, "_score_people", lambda *a, **k: {
        "state": "person", "source": "ai_model", "ai": {"status": "inferred", "submitted_at": wall[0],
        "updated_at": wall[0], "state": "person", "confidence": .9}})
    frame = np.full((48, 64, 3), 100, np.uint8)
    alarms = []
    monitor.register_callback("on_alarm", lambda *a, **k: alarms.append(wall[0]))
    for second in range(140):
        delta[0] = 4.0 if second in {59, 119} else 1.0
        wall[0] += delta[0]
        prior = monitor.state_machine.context.trap_timer
        monitor._process_frame(frame)
        if delta[0] > 3:
            assert monitor.state_machine.context.trap_timer == prior
        if alarms:
            break
    assert len(alarms) == 1
    assert monitor.state_machine.context.trap_timer == 90


def test_telemetry_never_copies_rtsp_token_or_freeform_errors():
    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://password@camera"))
    monitor._latest_stats = {"state": {"state": "SUSPECT", "trap_timer": 44, "error": "operator-token"},
                             "occupancy": {"ai": {"reason": "rtsp://secret@camera", "confidence": .8}}}
    payload = json.dumps(sample_monitor("channel", monitor))
    assert "rtsp" not in payload and "operator-token" not in payload and "secret" not in payload
    assert json.loads(payload)["state"]["trap_timer"] == 44


def test_real_alarm_websocket_delivers_broadcast_and_heartbeat(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api import monitoring
    manager = monitoring.ConnectionManager()
    monkeypatch.setattr(monitoring, "manager", manager)
    app = FastAPI()
    app.include_router(monitoring.router)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/alarms") as socket:
            socket.send_text("ping")
            assert socket.receive_text() == "pong"
            client.portal.call(monitoring.push_alarm, {"id": "synthetic-test-only", "alarm_type": "trap"})
            assert socket.receive_json() == {"type": "new_alarm", "data": {"id": "synthetic-test-only", "alarm_type": "trap"}}
