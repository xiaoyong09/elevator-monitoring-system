"""Image/state consistency across callbacks, queued media work and later queries."""
from datetime import datetime, timedelta
from types import SimpleNamespace
import copy
import time

import cv2
from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.api.elevators import router
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.state_machine import StateConfig, StateMachine
from backend.models.alarm import AlarmType
from backend.models.config import SystemConfig
from backend.runtime_context import RuntimeContext, bind_runtime
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService
from backend.services.elevator_service import ElevatorService


@pytest.fixture
def service(tmp_path, monkeypatch):
    db=DatabaseService(str(tmp_path/'data/elevator.db'))
    alarm=AlarmService(db)
    service=ElevatorService(db,alarm,system_config=SystemConfig(enable_voice=False,enable_push=False))
    monkeypatch.setattr(service,'_capture_alarm_event_spool',lambda *args:{})
    monkeypatch.setattr(service,'_attach_alarm_event_video',lambda *args:None)
    monkeypatch.setattr(service,'_attach_alarm_evidence_frames',lambda *args:None)
    return service


@pytest.mark.parametrize('alarm_type',[AlarmType.TRAP,AlarmType.DOOR_BLOCK,AlarmType.DOOR_CYCLE])
def test_later_closed_door_cannot_replace_trigger_image_and_state(service,alarm_type):
    elevator=service.create_elevator(name='Event device',rtsp_url='rtsp://192.0.2.1/video')
    original=np.full((24,24,3),40,np.uint8)
    sample=dict(frame_id=7,captured_at=datetime.now().isoformat(),processed_at=datetime.now().isoformat(),
                frame=original,stats={'door':{'state':'open'},'motion':{'running_evidence':{'confirmed':False}}})
    monitor=SimpleNamespace(get_decision_sample=lambda **kwargs:{**copy.deepcopy(sample),'frame':sample['frame'].copy()},
                            get_latest_stats=lambda:{'door':{'state':'closed'}})
    service._monitors[elevator.id]=monitor
    context=SimpleNamespace(elevator_id=elevator.id,trap_timer=90,door_timer=60)
    alarm=service._create_monitor_alarm(elevator,alarm_type,context)
    # Simulate queue delay: object removed, door closed, newest frame different.
    original[:]=240
    sample.update(frame_id=8,frame=np.full((24,24,3),240,np.uint8),stats={'door':{'state':'closed'}})
    service.process_pending_alarm_jobs()
    saved=service.alarm_service.get_alarm(alarm.id)
    assert saved.extra_data['trigger_evidence']['door']['state']=='open'
    assert saved.extra_data['snapshot_capture']['frame_id']==7
    assert saved.extra_data['snapshot_capture']['paired']
    image_path=service._alarm_snapshot_root.parent.parent / saved.images[0]
    image=cv2.imdecode(np.frombuffer(image_path.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
    assert image.mean()<80


def test_no_trigger_frame_never_substitutes_later_image(service):
    elevator=service.create_elevator(name='No frame',rtsp_url='rtsp://192.0.2.1/video')
    sample=[None]
    monitor=SimpleNamespace(get_decision_sample=lambda **kwargs:sample[0],get_latest_stats=lambda:{},
                            get_latest_frame=lambda:np.full((24,24,3),240,np.uint8))
    service._monitors[elevator.id]=monitor
    alarm=service._create_monitor_alarm(elevator,AlarmType.DOOR_BLOCK,SimpleNamespace(elevator_id=elevator.id))
    sample[0]=dict(frame=np.full((24,24,3),240,np.uint8),stats={})
    service.process_pending_alarm_jobs()
    assert not alarm.images
    assert alarm.extra_data['snapshot_capture']['reason']=='frozen_trigger_frame_unavailable'


def test_state_callback_freezes_current_decision_not_last_published_stats(monkeypatch):
    m=ElevatorMonitor(ElevatorConfig())
    m.state_machine=StateMachine('test',StateConfig(consecutive_frames=1,suspect_threshold=2))
    wall=[1000.]
    monkeypatch.setattr(time,'time',lambda:wall[0])
    monkeypatch.setattr(m,'_get_elapsed_state_seconds',lambda:1.)
    monkeypatch.setattr(m.door_detector,'detect',lambda frame:(False,123.))
    monkeypatch.setattr(m.motion_detector,'detect',lambda frame:(False,{}))
    monkeypatch.setattr(m,'_score_people',lambda *args,**kwargs:dict(state='person',source='ai_model',
        confidence=.9,ai=dict(status='inferred',submitted_at=wall[0],updated_at=wall[0])))
    samples=[]
    m.state_machine.register_callback('on_alarm',lambda *args,**kwargs:samples.append(m.get_decision_sample(trigger=True)))
    frame=np.random.default_rng(3).integers(40,200,(80,80,3),dtype=np.uint8)
    for _ in range(12):
        m._handle_frame_success(frame)
        m._process_frame(frame)
        wall[0]+=1
    assert samples
    trigger=samples[0]
    assert trigger['stats']['door']['variance']==123.
    assert trigger['stats']['sample']['frame_id']==trigger['frame_id']
    assert trigger['frame_id']<m.get_decision_sample()['frame_id']


def test_decision_api_returns_atomic_image_state_and_sample_time(monkeypatch):
    m=ElevatorMonitor(ElevatorConfig())
    stamp=datetime.now().isoformat()
    with m._sample_lock:
        m._decision_sample=dict(frame_id=12,captured_at=stamp,processed_at=stamp,
            frame=np.full((20,20,3),66,np.uint8),stats={'sample':{'frame_id':12},'door':{'state':'closed'}})
    app=FastAPI();app.include_router(router)
    bind_runtime(app,RuntimeContext(system_config=SystemConfig(auth_enabled=False),
        elevator_service=SimpleNamespace(get_monitor=lambda id:m)))
    client=TestClient(app)
    response=client.get('/api/elevators/test/decision-sample')
    assert response.status_code==200
    data=response.json()
    assert data['frame_id']==data['stats']['sample']['frame_id']==12
    assert data['image'].startswith('data:image/jpeg;base64,')
    assert data['captured_at']==stamp and data['age_seconds']>=0
    # Copy ownership: a consumer cannot mutate the next returned sample.
    sample=m.get_decision_sample();sample['frame'][:]=255;sample['stats']['door']['state']='open'
    assert m.get_decision_sample()['frame'].mean()==66
    assert m.get_decision_sample()['stats']['door']['state']=='closed'


def test_alarm_annotations_require_exact_frame_identity(service,monkeypatch):
    elevator=service.create_elevator(name='Frame identity',rtsp_url='rtsp://192.0.2.1/video')
    frame=np.zeros((24,24,3),np.uint8)
    sample=dict(frame_id=9,captured_at=datetime.now().isoformat(),frame=frame,stats={'occupancy':{'ai':{
        'frame_id':8,'detections':[{'box':{'x':0,'y':0,'width':5,'height':5},'label':'person','confidence':.9}]}}})
    service._monitors[elevator.id]=SimpleNamespace(get_decision_sample=lambda **kw:copy.deepcopy(sample))
    annotated=[]
    monkeypatch.setattr(service,'_annotate_alarm_snapshot_frame',lambda *args:annotated.append(True))
    alarm=service._create_monitor_alarm(elevator,AlarmType.TRAP,SimpleNamespace(elevator_id=elevator.id))
    service.process_pending_alarm_jobs()
    assert not annotated and not alarm.extra_data['snapshot_capture']['annotated']
