"""Smoking temporal rules, isolation, native-frame evidence and speech priority."""
from datetime import datetime
import json
from pathlib import Path
from types import SimpleNamespace
import threading
import time

import cv2
from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.api.smoking import router
from backend.core.smoking_detector import SmokingSettings, SmokingConsensus, parse_yolo_candidates
from backend.models.config import SystemConfig
from backend.models.elevator import Elevator, ROIPosition
from backend.runtime_context import RuntimeContext, bind_runtime
from backend.services.smoking_service import SmokingService
from backend.tests.test_voice_lab import voice, finish, camera
from backend.services.voice_dispatcher import VoiceDispatcher
from backend.services.voice_lab_service import VoiceLabService


def candidate(track=1):
    return dict(track_id=track, confidence=.9, box=dict(x=115, y=110, width=12, height=8))


def make_service(tmp_path, worker_target=None):
    elevator = Elevator(id='test', name='Test', rtsp_url='rtsp://192.0.2.1/video')
    owner = SimpleNamespace(db=SimpleNamespace(db_path=str(tmp_path/'data/elevator.db')),
        get_elevator=lambda identifier: elevator if identifier == 'test' else None)
    service = SmokingService(owner, **({'worker_target': worker_target} if worker_target else {}))
    owner.smoking = service
    model = tmp_path/'fixture.onnx'; model.write_bytes(b'test-fixture-not-a-trained-model')
    return service, owner, elevator, SmokingSettings(mode='observe', model_path=str(model))


def job_for(service, settings, source=None):
    source = time.time() if source is None else source
    return dict(device_id='test', generation=service.generations.get('test', 0),
        frame=np.full((360,640,3), 60, np.uint8), source_time=source,
        sample=dict(frame_id=42, captured_at=datetime.fromtimestamp(source).isoformat()),
        people=[dict(track_id=1, box=dict(x=100,y=100,width=100,height=200))],
        ai_source_time=source, model_path=str(settings.resolved_model()), confidence=settings.confidence)


def stats_for(source=None):
    source = time.time() if source is None else source
    return dict(sample=dict(frame_id=42,captured_at=datetime.fromtimestamp(source).isoformat()),
        state=dict(state='SUSPECT', trap_timer=45), scene_health=dict(level='healthy'),
        occupancy=dict(ai=dict(status='inferred',submitted_at=source,roi=dict(x=0,y=0),
            detections=[dict(label='person',track_confirmed=True,track_id=1,confidence=.9,
                box=dict(x=100,y=100,width=100,height=200))])))


def test_single_class_output_and_no_wrong_coco_or_nan_acceptance():
    raw=np.array([[[100,101],[120,121],[10,10],[12,12],[.9,.8]]],np.float32)
    parsed=parse_yolo_candidates(raw)
    assert len(parsed)==1 and parsed[0]['confidence']==.9
    with pytest.raises(ValueError): parse_yolo_candidates(np.zeros((1,84,8400)))
    raw[0,0,:]=np.nan
    assert parse_yolo_candidates(raw)==[]


def test_requires_distinct_samples_same_person_and_duration():
    settings=SmokingSettings(); consensus=SmokingConsensus()
    assert consensus.observe(100,[candidate()],settings,now=0) is None
    assert consensus.observe(100,[candidate()],settings,now=1) is None
    assert consensus.observe(101,[candidate(2)],settings,now=1) is None
    assert consensus.observe(102,[candidate()],settings,now=2) is None
    assert consensus.observe(103,[candidate()],settings,now=3) is None
    event=consensus.observe(104,[candidate()],settings,now=4)
    assert event['observation_count']==3 and event['track_id']=='1'


def test_latch_cooldown_and_evidence_gap_do_not_repeat_old_event():
    s=SmokingSettings(); c=SmokingConsensus()
    events=[c.observe(100+i,[candidate()],s,now=i) for i in range(20)]
    assert len([event for event in events if event])==1
    for i in range(20,30): assert c.observe(100+i,[],s,now=i) is None
    for i in range(30,33): assert c.observe(100+i,[candidate()],s,now=i) is None
    c.reset()
    assert c.observe(400,[candidate()],s,now=150) is None
    assert c.observe(404,[candidate()],s,now=154) is None
    assert c.observe(405,[candidate()],s,now=155) is None
    assert c.observe(406,[candidate()],s,now=156) is not None


def test_default_off_no_process_and_voice_requires_explicit_review(tmp_path):
    service,_,_,settings=make_service(tmp_path)
    try:
        service.offer('test',np.zeros((360,640,3),np.uint8),stats_for())
        assert service.thread is None and service.process is None and not service.db_path.exists()
        with pytest.raises(ValueError): SmokingSettings(mode='voice')
        with pytest.raises(ValueError): service.configure('test',settings.model_copy(update=dict(mode='voice',field_validated=True)))
        service.configure('test',settings)
        restored=SmokingService(service.elevators)
        assert restored.status('test')['settings']['mode']=='observe'
        restored.close()
    finally: service.close()


@pytest.mark.parametrize('kind',['low_resolution','old_source','old_person','no_person','black','alarm','oversized'])
def test_unusable_or_safety_samples_never_start_model(tmp_path,kind):
    service,_,_,settings=make_service(tmp_path)
    try:
        service.configure('test',settings)
        frame=np.zeros((360,640,3),np.uint8); stats=stats_for()
        if kind=='low_resolution': frame=np.zeros((288,352,3),np.uint8)
        if kind=='old_source': stats['sample']['captured_at']=datetime.fromtimestamp(time.time()-5).isoformat()
        if kind=='old_person': stats['occupancy']['ai']['submitted_at']=time.time()-3
        if kind=='no_person': stats['occupancy']['ai']['detections']=[]
        if kind=='black': stats['scene_health']['level']='degraded'
        if kind=='alarm': stats['state']['state']='ALARM'
        if kind=='oversized': frame=np.zeros((1081,1920,3),np.uint8)
        service.offer('test',frame,stats)
        assert service.thread is None and not service.events('test')
        assert stats['state']['trap_timer']==45
    finally: service.close()


def test_monitor_offer_never_waits_for_background_db_lock(tmp_path):
    service,_,_,settings=make_service(tmp_path)
    service.configure('test',settings)
    entered=threading.Event(); release=threading.Event()
    def blocked():
        with service.lock: entered.set(); release.wait(3)
    thread=threading.Thread(target=blocked);thread.start();assert entered.wait(1)
    try:
        started=time.monotonic();service.offer('test',np.zeros((360,640,3),np.uint8),stats_for())
        assert time.monotonic()-started < .1 and not service.pending
    finally:release.set();thread.join();service.close()


def test_silent_event_retains_exact_frame_and_feedback_without_safety_writes(tmp_path):
    service,_,_,settings=make_service(tmp_path)
    service.configure('test',settings)
    try:
        end=time.time(); job=job_for(service,settings,end-2)
        for offset in range(3):
            job['source_time']=end-2+offset
            job['sample']['captured_at']=datetime.fromtimestamp(job['source_time']).isoformat()
            service._accept(job,dict(detections=[candidate()],inference_ms=40,model_sha256='a'*64))
        events=service.events('test');assert len(events)==1
        event=events[0]
        assert event['sample']['frame_id']==42 and event['voice']['status']=='silent_observation'
        assert event['mode']=='observe' and len(event['model_sha256'])==64
        path=service.image_path('test',event['id'])
        image=cv2.imdecode(np.frombuffer(path.read_bytes(),np.uint8),cv2.IMREAD_COLOR)
        assert image.shape==(360,640,3) and abs(image.mean()-60)<1
        assert not service.image_path('another-device',event['id'])
        assert service.feedback('test',event['id'],'false_positive','喝水')['feedback']=='false_positive'
        assert not (tmp_path/'data/elevator.db').exists()
        # A detector miss, settings refresh or backend restart must not bypass
        # the device-level speech cooldown and repeatedly disturb passengers.
        service.invalidate('test', 'person_temporarily_lost')
        for offset in range(3):
            service._accept(job_for(service,settings,end-2+offset),dict(detections=[candidate()]))
        assert len(service.events('test'))==1
        restored=SmokingService(service.elevators)
        try:
            for offset in range(3):
                restored._accept(job_for(restored,settings,end-2+offset),dict(detections=[candidate()]))
            assert len(restored.events('test'))==1
        finally:restored.close()
    finally:service.close()


def test_stale_result_disabled_generation_and_mask_cannot_form_event(tmp_path):
    service,_,elevator,settings=make_service(tmp_path)
    service.configure('test',settings)
    job=job_for(service,settings,time.time()-10)
    service._accept(job,dict(detections=[candidate()]))
    assert not service.consensus
    job=job_for(service,settings);service.invalidate('test')
    service._accept(job,dict(detections=[candidate()]))
    assert not service.consensus
    elevator.rois=[ROIPosition(type='mask',x=100,y=100,width=100,height=100)]
    end=time.time()
    for offset in range(3): service._accept(job_for(service,settings,end-2+offset),dict(detections=[candidate()]))
    assert not service.events('test')
    service.close()


def fake_worker(incoming,outgoing):
    while True:
        job=incoming.get()
        if job is None:return
        outgoing.put(dict(detections=[],inference_ms=1))


def test_spawned_worker_process_receives_source_and_closes(tmp_path):
    service,_,_,settings=make_service(tmp_path,fake_worker)
    service.configure('test',settings)
    try:
        service.offer('test',np.zeros((360,640,3),np.uint8),stats_for())
        deadline=time.monotonic()+8
        while time.monotonic()<deadline and service.status('test')['runtime'].get('state')!='observing': time.sleep(.05)
        assert service.status('test')['runtime']['state']=='observing'
        assert service.process.is_alive()
    finally:service.close()
    assert not service.thread.is_alive() and service.process is None


def test_real_prepared_model_runs_in_isolated_child_on_synthetic_negative(tmp_path):
    from backend.core.smoking_detector import DEFAULT_MODEL
    if not DEFAULT_MODEL.exists(): pytest.skip('试验模型尚未准备')
    service,_,_,settings=make_service(tmp_path)
    settings.model_path=str(DEFAULT_MODEL)
    service.configure('test',settings)
    try:
        service.offer('test',np.zeros((360,640,3),np.uint8),stats_for())
        deadline=time.monotonic()+8
        while time.monotonic()<deadline and service.status('test')['runtime'].get('state')!='observing': time.sleep(.05)
        state=service.status('test')['runtime']
        assert state['state']=='observing' and state['last_inference_ms']>0, state
        assert not service.events('test')
    finally:service.close()


def test_api_validation_auth_device_scope_and_existing_safety_config_is_unchanged(tmp_path):
    service,owner,elevator,settings=make_service(tmp_path)
    config=SystemConfig(auth_enabled=True,operator_token='test-token')
    app=FastAPI();app.include_router(router)
    bind_runtime(app,RuntimeContext(system_config=config,elevator_service=owner))
    client=TestClient(app);base='/api/elevators/test/smoking'
    before=elevator.to_dict()
    try:
        assert client.get(base).json()['settings']['mode']=='off'
        assert client.put(base+'/settings',json=settings.model_dump()).status_code==401
        headers={'X-Operator-Token':'test-token'}
        assert client.put(base+'/settings',json=settings.model_dump(),headers=headers).status_code==200
        assert client.put(base+'/settings',json={'mode':'voice'},headers=headers).status_code==422
        assert client.get('/api/elevators/missing/smoking').status_code==404
        assert client.get(base+'/events/..%2Fsecret/image').status_code==404
        assert client.get(base+'/events').json()['items']==[]
        assert elevator.to_dict()==before
    finally:service.close()


def test_smoking_speech_is_cached_lower_priority_and_preemptible(voice):
    dispatcher=voice.get_dispatcher();adapter=voice._adapter_registry['fake']
    warm=dispatcher.submit('smoking',elevator=camera(),prepare=True)
    assert finish(dispatcher,warm)['status']=='ready'
    adapter.gate=threading.Event()
    smoking=dispatcher.submit('smoking',elevator=camera(),scope='smoking:office')
    assert adapter.started.wait(1)
    urgent=dispatcher.submit('trap_alarm',elevator=camera(),scope='formal:office')
    assert finish(dispatcher,smoking)['status']=='cancelled'
    with pytest.raises(RuntimeError,match='safety_voice_active'):
        dispatcher.submit('smoking',elevator=camera(),scope='another-smoke')
    adapter.gate.set();assert finish(dispatcher,urgent)['status']=='sent'
    assert dispatcher.get(smoking['id'])['cache_hit']


def test_smoking_office_simulation_never_changes_production_state(voice):
    lab=VoiceLabService(RuntimeContext(voice_service=voice))
    try:
        session=lab.create(camera(),'camera_speaker')
        result=lab.trigger(session['id'],'smoking')
        assert not result['production_alarm_created'] and not result['work_order_created']
        assert '模拟测试' in result['jobs'][0]['text']
        assert finish(voice.get_dispatcher(),result['jobs'][0])['status']=='sent'
    finally:lab.close()


def test_expired_smoking_wait_does_not_send_but_delivery_has_full_budget(voice):
    dispatcher=VoiceDispatcher(voice,workers=1)
    adapter=voice._adapter_registry['fake'];adapter.gate=threading.Event()
    try:
        blocker=dispatcher.submit('comfort',elevator=camera(),scope='blocking',simulated=True)
        assert adapter.started.wait(1)
        late=dispatcher.submit('smoking',elevator=camera('second','192.0.2.11'),scope='late')
        with dispatcher.condition:
            job=dispatcher.jobs[late['id']]
            assert job['deadline']-job['created']==15 and job['start_deadline']-job['created']==3
            job['start_deadline']=time.monotonic()-1
        adapter.gate.set();assert finish(dispatcher,blocker)['status']=='sent'
        assert finish(dispatcher,late)['status']=='expired'
        assert all(host!='192.0.2.11' for host,_ in adapter.calls)
    finally:dispatcher.stop()
