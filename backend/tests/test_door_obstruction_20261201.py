import json
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from backend.core.doorway_obstruction import DoorwayObstruction, FailedClosureEvidence
from backend.core.roi_manager import ROI
from backend.core.state_machine import StateConfig, StateMachine
from backend.services.database import DatabaseService
from scripts.pilot_supervisor import RecoveryPolicy


def scene():
    empty = np.full((80, 80, 3), 70, np.uint8)
    occupied = empty.copy()
    occupied[35:65, 30:50] = 190
    roi = ROI('entry', 'entry', 'doorway', 10, 10, 60, 60)
    return empty, occupied, roi


def test_object_present_on_first_open_is_not_adopted_as_empty():
    _, occupied, roi = scene()
    detector = DoorwayObstruction()
    for _ in range(100):
        result = detector.update(occupied, roi, is_open=True, delta=1)
    assert not result['baseline_verified'] and result['baseline_required']
    assert detector.reference is None


def test_static_object_present_at_reopening_detected_using_persisted_baseline(tmp_path):
    empty, occupied, roi = scene()
    path = tmp_path / 'empty.npz'
    first = DoorwayObstruction(path)
    first.capture_empty([empty] * 6, roi)
    first.update(empty, roi, is_open=False, delta=1)
    restored = DoorwayObstruction(path)
    for _ in range(4):
        result = restored.update(occupied, roi, is_open=True, delta=.5)
    assert result['baseline_verified'] and result['stationary_target']
    assert result['target_ratio'] > .025


def test_uniform_light_shift_is_not_static_obstacle():
    empty, _, roi = scene()
    detector = DoorwayObstruction()
    detector.capture_empty([empty] * 6, roi)
    changed = np.full_like(empty, 140)
    assert not detector.update(changed, roi, is_open=True, delta=1)['stationary_target']


def test_monitor_pipeline_alarms_for_static_box_without_person_model(monkeypatch):
    from backend.core.elevator_monitor import ElevatorMonitor, ElevatorConfig
    from backend.core.door_detector import DoorDetection, DoorState
    empty, occupied, roi = scene()
    monitor = ElevatorMonitor(ElevatorConfig(door_consecutive_frames=1, door_block_time=60))
    monitor.set_door_roi(0, 0, 8, 20)
    monitor.set_doorway_roi(roi.x, roi.y, roi.width, roi.height)
    monitor.capture_empty_doorway([empty] * 6)
    monkeypatch.setattr(monitor, '_get_elapsed_state_seconds', lambda: .5)
    monkeypatch.setattr(monitor.door_detector, 'detect_state', lambda _: DoorDetection(DoorState.OPEN, 2000))
    alarms = []
    monitor.register_callback('on_door_block', lambda *a, **kw: alarms.append(kw))
    for _ in range(120): monitor._process_frame(occupied)
    assert len(alarms) == 1
    assert alarms[0]['door_timer'] == 60
    assert not monitor.config.ai_vision_enabled


def test_monitor_pipeline_infers_failed_closures_without_visible_object(monkeypatch):
    from backend.core.elevator_monitor import ElevatorMonitor, ElevatorConfig
    from backend.core.door_detector import DoorDetection, DoorState
    empty, _, _ = scene()
    monitor = ElevatorMonitor(ElevatorConfig(door_consecutive_frames=1))
    monitor.set_door_roi(0, 0, 8, 20)
    monkeypatch.setattr(monitor, '_get_elapsed_state_seconds', lambda: .5)
    phase = ['open']
    monkeypatch.setattr(monitor.door_detector, 'detect_state', lambda _: DoorDetection(DoorState(phase[0]), 2000))
    events = []
    monitor.register_callback('on_door_block', lambda *a, **kw: events.append(kw))
    sequence = ['open']*10 + ['closing']*4 + ['opening']*2
    for index in range(140):
        phase[0] = sequence[index % len(sequence)]
        monitor._process_frame(empty)
    assert len(events) == 1
    assert events[0]['obstruction_reason'] == 'repeated_failed_closure'
    assert not events[0]['obstruction_evidence']['object_identified']


def test_moving_or_geometry_changed_reference_rejected(tmp_path):
    empty, occupied, roi = scene()
    detector = DoorwayObstruction(tmp_path / 'ref.npz')
    with pytest.raises(ValueError, match='not_stable'):
        detector.capture_empty([empty, occupied, empty, occupied], roi)
    detector.capture_empty([empty] * 4, roi)
    roi.x += 1
    result = detector.update(occupied, roi, is_open=True, delta=1)
    assert not result['baseline_verified'] and result['baseline_required']
    assert not detector.path.exists()


def test_repeated_failed_closing_can_alert_without_identifying_tiny_object():
    tracker = FailedClosureEvidence()
    alerts = []
    sequence = ['open'] * 10 + ['closing'] * 4 + ['opening'] * 2
    for _ in range(8):
        for state in sequence:
            result = tracker.update(state, valid=True, traffic=False, delta=.5)
            if result['alert']: alerts.append(result)
    assert len(alerts) == 1
    assert alerts[0]['failed_closure_count'] >= 3
    assert alerts[0]['unclosed_seconds'] >= 60
    assert not alerts[0]['object_identified']


@pytest.mark.parametrize('mode', ['normal_complete_cycles', 'normal_open_dwell', 'single_rebound', 'traffic', 'invalid_video', 'gap', 'single_frame_glint'])
def test_normal_use_and_bad_video_cannot_satisfy_failed_closure_alarm(mode):
    tracker = FailedClosureEvidence()
    for t in range(240):
        state = ['open'] * 5 + ['closing'] * 3 + ['opening'] * 2
        if mode == 'normal_complete_cycles': state = ['closed', 'opening', 'open', 'closing', 'closing', 'closed']
        if mode in {'normal_open_dwell', 'single_rebound'}: state = ['open']
        if mode == 'single_frame_glint': state = ['open', 'closing', 'open']
        if mode == 'single_rebound' and t in {3, 4}: state = ['closing']
        result = tracker.update(state[t % len(state)], valid=mode != 'invalid_video', traffic=mode == 'traffic', delta=4 if mode == 'gap' else .5)
        assert not result['alert']


def test_confirmations_run_in_parallel_and_alarm_at_sixty_valid_seconds():
    machine = StateMachine('field', StateConfig(consecutive_frames=5, door_block_time=60, door_block_quiet_time=3))
    fired = []
    machine.register_callback('on_door_block', lambda c, **kw: fired.append(kw))
    for _ in range(119):
        machine.update_door_status(True, delta_seconds=.5, door_block_confirmed=True)
    assert not fired
    machine.update_door_status(True, delta_seconds=.5, door_block_confirmed=True)
    assert fired[0]['door_timer'] == 60


def test_door_elapsed_is_not_clipped_by_person_timer_delta():
    machine = StateMachine('field', StateConfig(consecutive_frames=1, door_block_time=60))
    for _ in range(50):
        machine.process_frame(True, False, False, delta_seconds=1, door_delta_seconds=1.2,
                              door_block_confirmed=True, occupancy_evidence_valid=False)
    assert machine.context.door_timer < 1e-6


def test_recovery_policy_needs_three_failures_and_stops_restart_loop():
    policy = RecoveryPolicy(startup_grace=60)
    policy.launched(0)
    assert policy.observe(50, alive=True, healthy=False) == 'keep'
    assert policy.observe(65, alive=True, healthy=False) == 'keep'
    assert policy.observe(70, alive=True, healthy=False) == 'keep'
    assert policy.observe(75, alive=True, healthy=False) == 'restart'
    for instant in (90, 110):
        policy.launched(instant)
        assert policy.observe(instant+1, alive=False, healthy=False) == 'restart'
    assert policy.observe(120, alive=False, healthy=False) == 'stop'


def test_healthy_probe_clears_failure_streak():
    policy = RecoveryPolicy(startup_grace=0)
    for instant in range(20):
        assert policy.observe(instant, alive=True, healthy=instant % 2 == 0) == 'keep'


def test_database_failed_connect_releases_writer_lock(tmp_path, monkeypatch):
    db = DatabaseService(str(tmp_path / 'db.sqlite'))
    def fail(): raise OSError('test connect failure')
    monkeypatch.setattr(db, '_connect', fail)
    with pytest.raises(OSError):
        with db._get_connection(write=True): pass
    assert not db._write_lock.locked()
    assert db.diagnostics()['connection_failures'] == 1


def test_empty_doorway_api_requires_auth_and_explicit_confirmation(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from backend.api.elevators import router
    from backend.runtime_context import RuntimeContext, bind_runtime
    called = []
    monitor = SimpleNamespace(capture_verified_empty_doorway=lambda: called.append(True) or {'verified': True})
    service = SimpleNamespace(get_monitor=lambda identifier: monitor)
    app = FastAPI()
    bind_runtime(app, RuntimeContext(system_config=SimpleNamespace(auth_enabled=True, operator_token='test-only'), elevator_service=service))
    app.include_router(router)
    with TestClient(app) as client:
        assert client.post('/api/elevators/test/doorway-baseline', json={'confirmed_empty': True}).status_code == 401
        headers = {'X-Operator-Token': 'test-only'}
        assert client.post('/api/elevators/test/doorway-baseline', json={'confirmed_empty': False}, headers=headers).status_code == 400
        assert not called
        assert client.post('/api/elevators/test/doorway-baseline', json={'confirmed_empty': True}, headers=headers).json()['verified']
    assert called == [True]


@pytest.mark.skipif(__import__('os').name != 'nt', reason='Windows process ownership verification')
def test_watchdog_restarts_hung_owned_worker_and_leaves_no_orphan(tmp_path):
    import os
    import socket
    import subprocess
    import sys
    from urllib.request import ProxyHandler, build_opener
    from scripts.video_pilot_release import RELEASE
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    listener.close()
    trigger = tmp_path / 'hang-once'
    worker_file = tmp_path / 'worker.py'
    worker_file.write_text('''import http.server,json,os,time,sys
from pathlib import Path
class Handler(http.server.BaseHTTPRequestHandler):
 def do_GET(self):
  marker=Path(sys.argv[2])
  if marker.exists():
   marker.unlink()
   time.sleep(30)
  data={"status":"healthy","release":sys.argv[3],"pid":os.getpid()} if self.path=="/health" else {"resume_complete":True,"running_monitor_ids":[]}
  payload=json.dumps(data).encode();self.send_response(200);self.end_headers();self.wfile.write(payload)
 def log_message(self,*args):pass
http.server.HTTPServer(("127.0.0.1",int(sys.argv[1])),Handler).serve_forever()
''', encoding='utf-8')
    (tmp_path / 'config').mkdir()
    (tmp_path / 'config/system.json').write_text('{"operator_token":"test"}', encoding='utf-8')
    real_python = getattr(sys, '_base_executable', sys.executable)
    command = [real_python, str(worker_file), str(port), str(trigger), RELEASE]
    code = (f'import sys;sys.path[:0]={sys.path!r};from scripts.pilot_supervisor import run_supervised;'
            f'from pathlib import Path;run_supervised({command!r},Path({str(tmp_path)!r}),{port},{RELEASE!r},'
            'no_browser=True,startup_grace=1,failure_limit=2,interval=.2)')
    opener = build_opener(ProxyHandler({}))
    def health():
        try:
            with opener.open(f'http://127.0.0.1:{port}/health', timeout=.3) as response:
                return json.load(response)
        except Exception: return None
    def wait_pid(old=None):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            result = health()
            if result and result['pid'] != old: return result['pid']
            time.sleep(.1)
        raise TimeoutError('test worker did not recover')
    with (tmp_path / 'test.log').open('wb') as log:
        parent = subprocess.Popen([real_python, '-c', code], stdout=log, stderr=log, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            first = wait_pid()
            time.sleep(1.2)
            trigger.touch()
            second = wait_pid(old=first)
            assert first != second
            assert 'recovery_restart' in (tmp_path / 'logs/video-only/service-events.jsonl').read_text(encoding='utf-8')
        finally:
            parent.terminate(); parent.wait(timeout=10)
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and health() is not None: time.sleep(.1)
    assert health() is None


def test_large_textured_obstacle_covering_over_80_percent_is_detected():
    empty, _, roi = scene()
    occupied = empty.copy()
    # Fill >85% of the doorway ROI with textured obstacle pixels
    yy, xx = np.ogrid[:80, :80]
    pattern = 150 + ((xx * 7 + yy * 13) % 50)
    occupied[12:68, 12:68] = pattern[12:68, 12:68, None]

    detector = DoorwayObstruction()
    detector.capture_empty([empty] * 6, roi)
    for _ in range(4):
        result = detector.update(occupied, roi, is_open=True, delta=0.5)

    assert result["target_ratio"] > 0.8
    assert result["stationary_target"] is True


def test_prolonged_open_door_fallback_alarms_without_baseline(monkeypatch):
    from backend.core.elevator_monitor import ElevatorMonitor, ElevatorConfig
    from backend.core.door_detector import DoorDetection, DoorState

    empty, _, _ = scene()
    monitor = ElevatorMonitor(
        ElevatorConfig(door_consecutive_frames=1, door_block_time=60, door_block_quiet_time=3)
    )
    monitor.set_door_roi(0, 0, 8, 20)
    monkeypatch.setattr(monitor, "_get_elapsed_state_seconds", lambda: 0.5)
    monkeypatch.setattr(monitor.door_detector, "detect_state", lambda _: DoorDetection(DoorState.OPEN, 2000))

    alarms = []
    monitor.register_callback("on_door_block", lambda *a, **kw: alarms.append(kw))

    for _ in range(126):
        monitor._process_frame(empty)

    assert len(alarms) == 1
    assert alarms[0]["obstruction_reason"] == "prolonged_door_open"
    assert alarms[0]["door_timer"] >= 60
