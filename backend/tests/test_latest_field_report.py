"""Regressions for Dec 3 field report; reported field passes aren't rerun claims."""
import time
from types import SimpleNamespace
import numpy as np
import pytest

from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.core.person_count_review import PersonCountReview
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.door_detector import DoorDetector, DoorROI
from backend.core.state_machine import ElevatorState, StateConfig, StateMachine
from backend.models.elevator import Elevator, ROIPosition
from backend.services.running_readiness import running_readiness
from scripts.pilot_telemetry import sample_monitor
from backend.api.elevators import router
from backend.runtime_context import RuntimeContext, bind_runtime
from backend.models.config import SystemConfig
from fastapi import FastAPI
from fastapi.testclient import TestClient
from datetime import datetime, timedelta
import base64
import cv2


def step(m, **kwargs):
    values=dict(is_door_open=False,is_moving=True,cabin_running=False,has_people=True,
                door_state='closed',occupancy_state='person',delta_seconds=1.)
    values.update(kwargs)
    return m.process_frame(**values)


def test_alarm_evidence_loss_does_not_erase_already_triggered_timer():
    m=StateMachine('field',StateConfig(consecutive_frames=1,suspect_threshold=5))
    alarms=[]
    m.register_callback('on_alarm',lambda *a,**kw:alarms.append(True))
    for _ in range(8):step(m)
    before=m.context.trap_timer
    assert m.context.state==ElevatorState.ALARM
    for _ in range(40):step(m,occupancy_evidence_valid=False,evidence_valid=False)
    assert m.context.state==ElevatorState.ALARM and m.context.trap_timer==before
    assert not m.context.last_timer_reset
    step(m)
    assert len(alarms)==1
    step(m,is_door_open=True,door_state='open')
    assert m.context.trap_timer==0 and m.context.last_timer_reset['previous_seconds']==before
    assert m.context.last_timer_reset['reason']=='door_opened'
    assert m.context.last_timer_reset['door_state']=='open'
    assert m.context.last_timer_reset['state']=='ALARM'


def test_absence_reset_is_not_falsely_attributed_to_door_open():
    m=StateMachine('field',StateConfig(consecutive_frames=1))
    for _ in range(50):step(m)
    for _ in range(5):step(m,has_people=False,occupancy_state='none')
    reset=m.context.last_timer_reset
    assert reset['reason']=='people_left_confirmed' and reset['door_state']=='closed'
    assert reset['occupancy_state']=='none' and not reset['has_people']
    assert reset['door_evidence_valid'] and reset['occupancy_evidence_valid']
    assert m.context.timer_reset_sequence==1
    # Subsequent open observations must not produce a new zero-to-zero reset.
    for _ in range(6):step(m,is_door_open=True,door_state='open')
    assert m.context.timer_reset_sequence==1


def test_person_count_spike_does_not_change_stable_estimate_and_real_increase_does():
    review=PersonCountReview()
    for t in (100,101,102):result=review.update(1,t)
    assert result['reviewed_person_count']==1
    result=review.update(2,103)
    assert result['reviewed_person_count']==1 and result['count_review_pending']
    result=review.update(1,104)
    assert result['reviewed_person_count']==1 and not result['count_review_pending']
    for t in (105,106,107):result=review.update(2,t)
    assert result['reviewed_person_count']==2 and not result['count_review_pending']


def test_count_review_requires_distinct_source_images_and_gap_discards_old_count():
    review=PersonCountReview()
    for _ in range(100):result=review.update(2,100)
    assert result['reviewed_person_count'] is None and result['count_review_samples']==1
    review.update(2,101);assert review.update(2,102)['reviewed_person_count']==2
    assert review.update(1,110)['reviewed_person_count'] is None
    assert review.update(1,float('nan'))['count_candidate'] is None


def test_reviewed_count_does_not_remove_raw_model_results_or_become_occupancy():
    detector=AIVisionDetector(AIVisionConfig(enabled=True))
    detections=[dict(class_id=0,confidence=.9,track_confirmed=True),dict(class_id=0,confidence=.4,track_confirmed=True)]
    for t in (100,101,102):
        result=detector._build_detection_result(detections,inference_ms=1,submitted_at=t,roi=None)
    assert result['person_count']==2 and result['confirmed_person_count']==2
    assert result['count_eligible_person_count']==1 and result['reviewed_person_count']==1
    assert result['state']=='person' and result['confidence']==.9
    detector.reset()
    assert detector._count_review.result()['reviewed_person_count'] is None


def test_no_motion_rois_is_explicit_not_an_engine_failure(monkeypatch):
    m=ElevatorMonitor(ElevatorConfig())
    m._pipeline_timing['frame_interval_seconds']=1
    region=m._detect_motion_regions(np.zeros((60,60,3),np.uint8))
    assert not m._fuse_motion_signal(True,dict(regions=region),dict(visible=False),False)
    result=m._running_evidence
    assert result['region_status']=='not_configured' and result['configured_region_count']==0
    readiness=m.get_diagnostics()['running_readiness']
    assert readiness['status']=='unavailable' and readiness['blockers']==['floor_roi_missing']
    assert not readiness['rust_engine_required'] and not readiness['digit_ocr_implemented']


@pytest.mark.parametrize('reason,region',[
    ('invalid',dict(valid=False,is_running=True,confidence=.9,flow_angle=0)),
    ('inactive',dict(valid=True,is_running=False,confidence=.9,flow_angle=0)),
    ('direction_missing',dict(valid=True,is_running=True,confidence=.9)),
    ('low_confidence',dict(valid=True,is_running=True,confidence=.2,flow_angle=0)),
])
def test_motion_rejection_reasons(reason,region):
    m=ElevatorMonitor(ElevatorConfig())
    m._pipeline_timing['frame_interval_seconds']=1
    m._fuse_motion_signal(True,dict(regions=dict(regions=[region])),dict(visible=False),False)
    assert m._running_evidence['rejected_regions'][reason]==1
    assert m._running_evidence['region_status']=='no_qualified_regions'


def test_floor_quality_uses_source_pixels_not_enlarged_patch():
    m=ElevatorMonitor(ElevatorConfig())
    m.set_floor_display_roi(0,0,8,10)
    frame=np.random.default_rng(3).integers(0,255,(288,352,3),dtype=np.uint8)
    floor=m._detect_floor_display_signal(frame,1.)
    assert floor['quality']['assessment']=='too_small' and floor['quality']['width']==8
    assert not floor['quality']['digit_ocr_available']
    m._fuse_motion_signal(False,{},floor,False)
    assert 'floor_image_quality_insufficient' in m.get_diagnostics()['running_readiness']['blockers']


def test_uniform_floor_does_not_claim_readable_ocr():
    m=ElevatorMonitor(ElevatorConfig());m.set_floor_display_roi(0,0,30,40)
    floor=m._detect_floor_display_signal(np.full((60,60,3),100,np.uint8),1.)
    assert floor['quality']['assessment']=='unusable'
    assert floor['quality']['backend']=='pixel_change_not_digit_ocr'


def test_hysteresis_is_explained_without_changing_door_threshold():
    detector=DoorDetector(roi=DoorROI(0,0,16,16),variance_threshold=500,consecutive_frames=2)
    for _ in range(2):detector._apply_observation(is_open=True,variance=600)
    detector._apply_observation(is_open=detector._is_variance_open(385),variance=385)
    status=detector.get_status()
    assert status['state']=='open' and status['hysteresis_band']
    assert status['variance_evidence']=='hysteresis' and status['close_threshold']==375


def test_floor_inspection_returns_native_crop_and_rejects_stale_or_missing_roi():
    frame=np.random.default_rng(3).integers(0,255,(288,352,3),dtype=np.uint8)
    sample=dict(frame_id=42,captured_at=datetime.now().isoformat(),frame=frame,
                stats=dict(floor_display=dict(roi=dict(x=20,y=30,width=10,height=15),quality={})))
    app=FastAPI();app.include_router(router)
    bind_runtime(app,RuntimeContext(system_config=SystemConfig(auth_enabled=False),
        elevator_service=SimpleNamespace(get_monitor=lambda id:SimpleNamespace(get_decision_sample=lambda:sample))))
    client=TestClient(app)
    response=client.get('/api/elevators/test/floor-display-sample')
    assert response.status_code==200
    result=response.json()
    crop=cv2.imdecode(np.frombuffer(base64.b64decode(result['image'].split(',')[1]),np.uint8),cv2.IMREAD_COLOR)
    assert crop.shape[:2]==(15,10) and not result['digit_ocr_available']
    assert result['source_width']==352 and result['frame_id']==42
    sample['captured_at']=(datetime.now()-timedelta(seconds=5)).isoformat()
    assert client.get('/api/elevators/test/floor-display-sample').status_code==409
    sample['captured_at']=datetime.now().isoformat();sample['stats']={}
    assert client.get('/api/elevators/test/floor-display-sample').status_code==409


def test_telemetry_retains_reset_sequence_and_count_ambiguity():
    monitor=ElevatorMonitor(ElevatorConfig())
    monitor._latest_stats=dict(state=dict(timer_reset_sequence=3,last_timer_reset=dict(sequence=3,
        reason='people_left_confirmed',door_state='closed',previous_seconds=76.2,occupancy_state='none')),
        occupancy=dict(ai=dict(person_count=2,reviewed_person_count=1,count_review_pending=True)))
    result=sample_monitor('redacted',monitor)
    assert result['state']['last_timer_reset']['previous_seconds']==76.2
    assert result['state']['last_timer_reset']['door_state']=='closed'
    assert result['ai']['reviewed_person_count']==1 and result['ai']['person_count']==2
