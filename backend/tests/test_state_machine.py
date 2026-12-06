"""电梯状态机单元测试"""

import pytest

from backend.core.state_machine import ElevatorState, StateConfig, StateMachine


@pytest.fixture
def machine():
    return StateMachine(
        elevator_id="test-elevator",
        config=StateConfig(
            suspect_threshold=2.0,
            tip_notification_time=1.0,
            door_block_time=5.0,
            consecutive_frames=1,
        ),
    )


def test_idle_to_running_when_door_closed_and_moving(machine):
    """门关 + 运动 -> RUNNING"""
    events = []
    machine.register_callback("on_state_change", lambda ctx, **kwargs: events.append(kwargs.get("new_state")))

    machine.process_frame(is_door_open=False, is_moving=True, has_people=False)

    assert machine.context.state == ElevatorState.RUNNING
    assert ElevatorState.RUNNING in events


def test_idle_to_suspect_when_door_closed_and_still_with_occupancy(machine):
    """门关 + 静止 + 有人 -> SUSPECT"""
    machine.process_frame(is_door_open=False, is_moving=False, has_people=True)

    assert machine.context.state == ElevatorState.SUSPECT


def test_suspect_to_alarm_after_timeout(machine):
    """SUSPECT 持续超时 -> ALARM"""
    alarms = []
    machine.register_callback("on_alarm", lambda ctx, **kwargs: alarms.append("alarm"))

    machine.process_frame(is_door_open=False, is_moving=False, has_people=True)
    assert machine.context.state == ElevatorState.SUSPECT

    machine.process_frame(is_door_open=False, is_moving=False, has_people=True, delta_seconds=2.5)

    assert machine.context.state == ElevatorState.ALARM
    assert "alarm" in alarms


def test_suspect_to_running_when_motion_detected(machine):
    """SUSPECT 中检测到运动 -> RUNNING"""
    machine.process_frame(is_door_open=False, is_moving=False, has_people=True)
    assert machine.context.state == ElevatorState.SUSPECT

    machine.process_frame(is_door_open=False, is_moving=True, has_people=True)
    assert machine.context.state == ElevatorState.RUNNING


def test_alarm_to_idle_when_door_opens(machine):
    """ALARM 状态下门开 -> IDLE"""
    machine.process_frame(is_door_open=False, is_moving=False, has_people=True)
    machine.process_frame(is_door_open=False, is_moving=False, has_people=True, delta_seconds=2.5)
    assert machine.context.state == ElevatorState.ALARM

    machine.process_frame(is_door_open=True, is_moving=False, has_people=True)
    assert machine.context.state == ElevatorState.IDLE


def test_running_to_idle_when_stopped_without_people(machine):
    """RUNNING 停止且无人 -> IDLE"""
    machine.process_frame(is_door_open=False, is_moving=True, has_people=False)
    assert machine.context.state == ElevatorState.RUNNING

    machine.process_frame(is_door_open=False, is_moving=False, has_people=False)
    assert machine.context.state == ElevatorState.IDLE


def test_unknown_door_evidence_pauses_trap_timer(machine):
    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        door_state="closed",
        delta_seconds=1.0,
    )
    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        door_state="closed",
        delta_seconds=1.0,
    )
    timer_before_pause = machine.context.trap_timer

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        door_state="unknown",
        evidence_valid=False,
        delta_seconds=30.0,
    )

    assert machine.context.evidence_paused is True
    assert machine.context.trap_timer == timer_before_pause


def test_door_transition_does_not_advance_door_block_timer(machine):
    machine.context.door_timer = 4.0

    machine.process_frame(
        is_door_open=True,
        is_moving=False,
        has_people=False,
        door_state="opening",
        delta_seconds=30.0,
    )

    assert machine.context.evidence_paused is True
    assert machine.context.door_timer == 4.0


def test_uncertain_occupancy_never_enters_trapped_person_suspect(machine):
    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        door_state="closed",
        delta_seconds=10.0,
    )

    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.uncertain_occupancy_timer > 0.0


def test_door_cycle_requires_complete_explicit_phase_sequence():
    machine = StateMachine(
        elevator_id="phase-cycle",
        config=StateConfig(
            consecutive_frames=1,
            door_cycle_window_seconds=30,
            door_cycle_count_threshold=2,
        ),
    )
    events = []
    machine.register_callback("on_door_cycle", lambda _ctx, **kwargs: events.append(kwargs))

    # A missing opening phase is not a complete cycle.
    for state in ("closed", "open", "closing", "closed"):
        machine.process_frame(
            is_door_open=state in {"open", "closing"},
            is_moving=False,
            has_people=False,
            door_state=state,
            evidence_valid=state in {"open", "closed"},
            delta_seconds=1.0,
        )
    assert events == []

    for _ in range(2):
        for state in ("opening", "open", "closing", "closed"):
            machine.process_frame(
                is_door_open=state in {"open", "closing"},
                is_moving=False,
                has_people=False,
                door_state=state,
                evidence_valid=state in {"open", "closed"},
                door_cycle_evidence_valid=True,
                delta_seconds=1.0,
            )

    assert len(events) == 1
    assert events[0]["cycle_count"] == 2


def test_door_block_requires_static_doorway_confirmation(machine):
    machine = StateMachine(
        elevator_id="doorway-block",
        config=StateConfig(door_block_time=2, door_block_quiet_time=1, consecutive_frames=1),
    )
    events = []
    machine.register_callback("on_door_block", lambda _ctx, **kwargs: events.append(kwargs))

    for _ in range(3):
        machine.update_door_status(
            True,
            delta_seconds=1.0,
            door_block_confirmed=False,
        )
    assert events == []

    machine.update_door_status(True, delta_seconds=1.0, door_block_confirmed=True)
    assert len(events) == 1
