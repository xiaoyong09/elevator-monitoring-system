"""Field regression: movement, pause/resume, pose transitions and legacy data."""
import json
import time

import numpy as np
import pytest

from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.evidence_consensus import EvidenceConsensus
from backend.core.state_machine import ElevatorState, StateConfig, StateMachine
from backend.models.elevator import Elevator, ElevatorConfig as DeviceConfig
from backend.services.database import DatabaseService


def step(machine, **overrides):
    values = dict(is_door_open=False, door_state='closed', is_moving=True,
                  cabin_running=False, has_people=True, occupancy_state='person', delta_seconds=1.)
    values.update(overrides)
    return machine.process_frame(**values)


def score(instant, state='person'):
    return dict(state=state, source='ai_model', confidence=.9 if state == 'person' else 0,
                ai=dict(status='inferred', submitted_at=instant, updated_at=instant, state=state))


def test_full_monitor_moving_person_alarms_without_cabin_evidence(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor._get_elapsed_state_seconds = lambda: 1.
    wall = [1000.]
    monkeypatch.setattr(time, 'time', lambda: wall[0])
    monkeypatch.setattr(monitor.door_detector, 'detect', lambda frame: (False, 10.))
    monkeypatch.setattr(monitor.motion_detector, 'detect', lambda frame: (True, dict(confidence=.99, flow_mag=2.)))
    monkeypatch.setattr(monitor, '_score_people', lambda *args, **kw: score(wall[0]))
    alarms = []
    monitor.register_callback('on_alarm', lambda **kw: alarms.append(kw))
    frame = np.random.default_rng(42).integers(50, 180, (100, 100, 3), dtype=np.uint8)
    timers = []
    for _ in range(110):
        monitor._process_frame(frame)
        timers.append(monitor.state_machine.context.trap_timer)
        wall[0] += 1
    assert alarms and monitor.state_machine.context.state == ElevatorState.ALARM
    assert timers == sorted(timers)
    assert not monitor.get_latest_stats()['motion']['is_running']
    assert monitor.get_latest_stats()['motion']['person_activity']


def test_running_pauses_without_erasing_and_stop_requires_reconfirmation():
    m = StateMachine('moving', StateConfig(consecutive_frames=1))
    for _ in range(30): step(m)
    before = m.context.trap_timer
    for _ in range(100): step(m, cabin_running=True)
    assert m.context.trap_timer == before
    assert m.context.timer_pause_reason == 'cabin_running_confirmed'
    step(m)
    assert m.context.trap_timer == before
    step(m)
    assert m.context.trap_timer == before
    step(m)
    assert m.context.trap_timer == before + 1


def test_reliable_open_clears_alarm_but_transition_and_one_open_do_not():
    m = StateMachine('door', StateConfig(consecutive_frames=3, suspect_threshold=5))
    for _ in range(12): step(m)
    assert m.context.state == ElevatorState.ALARM
    before = m.context.trap_timer
    step(m, door_state='opening')
    assert m.context.trap_timer == before
    step(m, door_state='open', is_door_open=True)
    assert m.context.trap_timer == before
    step(m, door_state='open', is_door_open=True)
    step(m, door_state='open', is_door_open=True)
    assert m.context.state == ElevatorState.IDLE and m.context.trap_timer == 0
    assert m.context.timer_reset_reason == 'door_opened'


def test_hold_never_adds_time_or_triggers_and_confirmed_empty_invalidates():
    m = StateMachine('hold', StateConfig(consecutive_frames=1, suspect_threshold=10))
    for _ in range(8): step(m)
    before = m.context.trap_timer
    for _ in range(3): step(m, occupancy_held=True)
    assert m.context.trap_timer == before and m.context.state != ElevatorState.ALARM
    for _ in range(5): step(m, has_people=False, occupancy_state='none')
    assert m.context.trap_timer == 0 and m.context.timer_reset_reason == 'people_left_confirmed'


def test_pose_hold_is_bounded_and_invalid_video_cancels_it(monkeypatch):
    c = EvidenceConsensus()
    for instant in range(100, 109):
        monkeypatch.setattr(time, 'time', lambda: instant)
        c.update(score(instant))
    for instant in range(109, 112):
        monkeypatch.setattr(time, 'time', lambda: instant)
        result = c.update(score(instant, 'none'))
        assert result['held'] and not result['confirmed'] and not result['empty_confirmed']
    monkeypatch.setattr(time, 'time', lambda: 112)
    assert c.update(score(112, 'none'))['empty_confirmed']
    assert not c.update(score(112), evidence_valid=False).get('held')


def test_unconfirmed_person_never_receives_pose_hold(monkeypatch):
    c = EvidenceConsensus()
    monkeypatch.setattr(time, 'time', lambda: 100)
    c.update(score(100))
    monkeypatch.setattr(time, 'time', lambda: 101)
    assert not c.update(score(101, 'none')).get('held')


def test_temporal_floor_evidence_requires_duration_and_clears_on_open(monkeypatch):
    m = ElevatorMonitor(ElevatorConfig())
    m._pipeline_timing['frame_interval_seconds'] = .5
    results = []
    for index in range(10):
        monkeypatch.setattr(time, 'time', lambda: 100+index*.5)
        results.append(m._fuse_motion_signal(False, {}, dict(configured=True, visible=True,
                       changed=True, changed_recently=True), False))
    assert not any(results[:5]) and results[-1]
    assert not m._fuse_motion_signal(True, {}, dict(visible=True, changed=True), True)


def test_global_or_structural_flow_alone_cannot_confirm_travel(monkeypatch):
    m = ElevatorMonitor(ElevatorConfig())
    m._pipeline_timing['frame_interval_seconds'] = 1.
    regions = [dict(valid=True, is_running=True, confidence=.9, flow_angle=.1,
                    roi=dict(x=i*20, y=0, width=10, height=10)) for i in range(2)]
    for index in range(10):
        monkeypatch.setattr(time, 'time', lambda: 100+index)
        assert not m._fuse_motion_signal(True, dict(regions=dict(regions=regions)), dict(visible=False), False)
    assert m._running_evidence['structural_support']


def test_single_floor_flash_never_confirms_travel(monkeypatch):
    m = ElevatorMonitor(ElevatorConfig())
    m._pipeline_timing['frame_interval_seconds'] = 1.
    for index in range(10):
        monkeypatch.setattr(time, 'time', lambda: 100+index)
        assert not m._fuse_motion_signal(False, {}, dict(visible=True, changed=index==1,
                                                       changed_recently=index<4), False)


def test_legacy_config_in_database_and_calibration_loads_and_roundtrips(tmp_path):
    db = DatabaseService(str(tmp_path/'elevator.db'))
    old = dict(suspect_threshold=123, door_block_occlusion_diff_threshold=25, future_option={'value': 4})
    device = Elevator.from_dict(dict(id='legacy', name='Legacy', config=old,
        last_calibration=dict(config=old, previous_config=old, door_baseline_reference_config=old)))
    assert db.save_elevator(device)
    restored = db.get_elevator('legacy')
    assert restored.config.suspect_threshold == 123
    assert restored.config.to_dict()['door_block_occlusion_diff_threshold'] == 25
    assert restored.last_calibration.previous_config.to_dict()['future_option'] == {'value': 4}
    assert db.save_elevator(restored)
    assert db.get_all_elevators()[0].config.to_dict() == old | DeviceConfig.from_dict(old).to_dict()


def test_invalid_video_cannot_alarm_even_with_stale_person():
    m = StateMachine('invalid', StateConfig(consecutive_frames=1, suspect_threshold=10))
    for _ in range(8): step(m)
    for _ in range(100): step(m, evidence_valid=False, occupancy_evidence_valid=False)
    assert m.context.state != ElevatorState.ALARM


def test_rebuilding_person_consensus_does_not_mean_person_left():
    m = StateMachine('review', StateConfig(consecutive_frames=1))
    for _ in range(30): step(m)
    before = m.context.trap_timer
    step(m, door_state='opening')
    for _ in range(8): step(m, has_people=False, occupancy_state='uncertain')
    assert m.context.trap_timer == before
    assert m.context.timer_pause_reason == 'person_reconfirmation_pending'
    step(m)
    assert m.context.trap_timer == before+1
    for _ in range(17): step(m, has_people=False, occupancy_state='uncertain')
    assert m.context.trap_timer == 0
    assert m.context.timer_reset_reason == 'occupancy_evidence_lost'


def test_pose_recovery_needs_two_fresh_positive_images_not_cached_result(monkeypatch):
    c=EvidenceConsensus()
    for instant in range(100,109):
        monkeypatch.setattr(time,'time',lambda:instant)
        c.update(score(instant))
    for instant in range(109,112):
        monkeypatch.setattr(time,'time',lambda:instant)
        c.update(score(instant,'none'))
    monkeypatch.setattr(time,'time',lambda:112)
    assert not c.update(score(112))['confirmed']
    assert not c.update(score(112))['confirmed']
    monkeypatch.setattr(time,'time',lambda:113)
    assert c.update(score(113))['confirmed']

