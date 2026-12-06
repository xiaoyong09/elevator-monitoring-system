"""Office voice integration with fake sound/network; never emits actual audio."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace
import threading
import time
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from backend.api.voice_lab import router
from backend.runtime_context import RuntimeContext, bind_runtime
from backend.models.config import SystemConfig
from backend.models.elevator import Elevator
from backend.services.voice_dispatcher import VoiceDispatcher, TERMINAL
from backend.services.voice_lab_service import VoiceLabService
from backend.services.voice_service import VoiceService
from backend.services.camera_talkback import _ControlledClient, TalkbackRequest, parse_rtsp_connection


class Renderer:
    def __init__(self, path):
        self.path = path
        self.calls = []

    def render(self, *, text, preset_key):
        import uuid
        self.calls.append((text, preset_key))
        folder = self.path / uuid.uuid4().hex
        folder.mkdir()
        path = folder / 'speech.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
            stream.writeframes(b'\0\0'*100)
        return str(path)


class Adapter:
    def __init__(self):
        self.calls = []
        self.lock = threading.Lock()
        self.active = set()
        self.overlapped = False
        self.gate = None
        self.started = threading.Event()
        self.uncertain = False

    def deliver(self, request):
        host = request.connection.host
        with self.lock:
            if host in self.active: self.overlapped = True
            self.active.add(host)
        self.calls.append((host, request.text))
        self.started.set()
        try:
            if self.gate:
                while not self.gate.wait(.01):
                    if request.cancel_event.is_set():
                        return dict(accepted=False, status='cancelled')
            if request.timing_callback: request.timing_callback()
            return dict(accepted=True, status='delivered', details={'response_timeout_assumed_success':self.uncertain})
        finally:
            with self.lock: self.active.discard(host)


@pytest.fixture
def voice(tmp_path, monkeypatch):
    service = VoiceService(enabled=True)
    service._camera_audio_renderer = Renderer(tmp_path)
    service._adapter_registry = {'fake': Adapter()}
    monkeypatch.setattr(service, 'describe_delivery_capability', lambda elevator=None:
                        dict(camera_delivery_supported=True, camera_adapter_key='fake'))
    monkeypatch.setattr(service, 'play_prepared_audio', lambda path, cancel: not cancel.is_set())
    yield service
    service.stop()


def camera(identifier='office', host='192.0.2.10'):
    return Elevator(id=identifier, name='Office test', rtsp_url=f'rtsp://user:secret@{host}/video')


def finish(dispatcher, job, timeout=3):
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        result = dispatcher.get(job['id'])
        if result['status'] in TERMINAL: return result
        time.sleep(.005)
    raise AssertionError(dispatcher.get(job['id']))


def test_submission_is_fast_even_when_camera_is_blocked_and_same_target_serializes(voice):
    d=voice.get_dispatcher();a=voice._adapter_registry['fake'];a.gate=threading.Event()
    started=time.perf_counter()
    first=d.submit('comfort',elevator=camera(),simulated=True,scope='one')
    assert time.perf_counter()-started < .2
    assert a.started.wait(1)
    second=d.submit('door_block',elevator=camera('alias'),simulated=True,scope='two')
    time.sleep(.03)
    assert len(a.calls)==1
    a.gate.set()
    assert finish(d,first)['status']=='sent' and finish(d,second)['status']=='sent'
    assert not a.overlapped


def test_prewarm_reused_and_volume_or_text_invalidates_cache(voice):
    d=voice.get_dispatcher()
    warm=d.submit('trap_alarm',target='local_speaker',scope='warm',simulated=True,prepare=True)
    assert finish(d,warm)['status']=='ready'
    job=finish(d,d.submit('trap_alarm',elevator=camera(),scope='play',simulated=True))
    assert job['cache_hit'] and job['render_ms'] is not None
    assert len(voice._camera_audio_renderer.calls)==1
    voice.set_volume(.3)
    next_job=finish(d,d.submit('trap_alarm',elevator=camera(),scope='volume',simulated=True))
    assert not next_job['cache_hit']
    voice.preset_messages['trap_warning']='New wording'
    assert not finish(d,d.submit('trap_alarm',elevator=camera(),scope='text',simulated=True))['cache_hit']


def test_duplicates_dont_accumulate_and_formal_alarm_preempts_test(voice):
    d=voice.get_dispatcher();a=voice._adapter_registry['fake'];a.gate=threading.Event()
    test=d.submit('comfort',elevator=camera(),simulated=True,scope='lab')
    assert a.started.wait(1)
    duplicate=d.submit('comfort',elevator=camera(),simulated=True,scope='lab')
    assert duplicate['id']==test['id'] and duplicate['deduplicated']
    urgent=d.submit('trap_alarm',elevator=camera(),scope='formal:office')
    assert finish(d,test)['status']=='cancelled'
    a.gate.set()
    assert finish(d,urgent)['status']=='sent'


def test_priority_order_cancellation_and_no_stale_audio(voice):
    d=VoiceDispatcher(voice,workers=1)
    a=voice._adapter_registry['fake'];a.gate=threading.Event()
    try:
        blocker=d.submit('comfort',elevator=camera(),scope='blocker',simulated=True)
        assert a.started.wait(1)
        low=d.submit('comfort',elevator=camera('other','192.0.2.11'),scope='low',simulated=True)
        urgent=d.submit('trap_alarm',elevator=camera('third','192.0.2.12'),scope='urgent')
        stale=d.submit('door_block',elevator=camera('fourth','192.0.2.13'),scope='stale',simulated=True)
        with d.condition:d.jobs[stale['id']]['deadline']=time.monotonic()-1
        a.gate.set()
        assert finish(d,urgent)['status']=='sent'
        assert finish(d,low)['status']=='sent'
        assert finish(d,stale)['status']=='expired'
        assert a.calls[1][0]=='192.0.2.12'
        assert all(host!='192.0.2.13' for host,_ in a.calls)
    finally:d.stop()


def test_camera_failure_never_falls_back_to_local_and_errors_are_redacted(voice,monkeypatch):
    monkeypatch.setattr(voice._adapter_registry['fake'],'deliver',lambda request: (_ for _ in ()).throw(
        RuntimeError('rtsp://admin:secret@private-host')))
    local=[]
    monkeypatch.setattr(voice,'play_prepared_audio',lambda *args:local.append(True))
    job=finish(voice.get_dispatcher(),voice.get_dispatcher().submit('trap_alarm',elevator=camera(),scope='test'))
    assert job['status']=='failed' and not local
    assert 'secret' not in json.dumps(job) and 'private-host' not in json.dumps(job)


def test_response_timeout_is_unconfirmed_not_success(voice):
    voice._adapter_registry['fake'].uncertain=True
    job=finish(voice.get_dispatcher(),voice.get_dispatcher().submit('trap_alarm',elevator=camera(),scope='test'))
    assert job['status']=='unconfirmed' and not job['accepted']
    assert job['first_audio_ms'] is None


def test_office_session_isolated_reminders_stop_and_audible_measurement(voice,monkeypatch):
    runtime=RuntimeContext(voice_service=voice)
    lab=VoiceLabService(runtime)
    try:
        s=lab.create(camera(),'camera_speaker',True,5)
        assert not voice._adapter_registry['fake'].calls
        s=lab.trigger(s['id'],'trap_alarm')
        identifier=s['id'];job=s['jobs'][0]
        assert finish(voice.get_dispatcher(),job)['status']=='sent'
        s=lab.confirm(identifier,job['id'],True,345.)
        assert s['jobs'][0]['first_audio_ms']==345.
        with lab.lock:lab.sessions[identifier]['next_reminder']=time.monotonic()-1
        lab.tick()
        assert lab.get(identifier)['reminder_count']==1
        stopped=lab.trigger(identifier,'door_opened')
        assert not stopped['active']
        assert not stopped['production_alarm_created'] and not stopped['work_order_created'] and not stopped['push_sent']
        assert all('模拟测试' in j['text'] for j in stopped['jobs'])
        with pytest.raises(ValueError):lab.trigger(identifier,'trap_alarm')
    finally:lab.close()


def test_session_expiry_and_voice_config_reload_cancel_without_replay(voice):
    runtime=RuntimeContext(voice_service=voice);lab=VoiceLabService(runtime)
    try:
        s=lab.create(camera(),'camera_speaker')
        lab.sessions[s['id']]['expires_at']=time.time()-1
        assert not lab.get(s['id'])['active']
        other=lab.create(camera(),'camera_speaker')
        runtime.voice_service=SimpleNamespace()
        assert not lab.get(other['id'])['active']
    finally:lab.close()


def test_authenticated_routes_and_fast_async_ack(voice):
    app=FastAPI();app.include_router(router)
    runtime=RuntimeContext(system_config=SystemConfig(auth_enabled=True,operator_token='token'),voice_service=voice,
        elevator_service=SimpleNamespace(get_elevator=lambda id:camera() if id=='office' else None))
    bind_runtime(app,runtime);client=TestClient(app);headers={'X-Operator-Token':'token'}
    body=dict(elevator_id='office',confirmed_test_device=True,target='camera_speaker')
    try:
        assert client.post('/api/voice-lab/sessions',json=body).status_code==401
        assert client.post('/api/voice-lab/sessions',json={**body,'confirmed_test_device':False},headers=headers).status_code==422
        response=client.post('/api/voice-lab/sessions',json=body,headers=headers)
        assert response.status_code==201
        identifier=response.json()['id'];url='/api/voice-lab/sessions/'+identifier
        a=voice._adapter_registry['fake'];a.gate=threading.Event()
        start=time.perf_counter()
        response=client.post(url+'/events',json={'event':'trap_alarm'},headers=headers)
        assert response.status_code==202 and time.perf_counter()-start < .5
        assert a.started.wait(1)
        assert client.get(url).status_code==401
        assert client.post(url+'/events',json={'event':'anything'},headers=headers).status_code==422
        result=client.delete(url,headers=headers)
        assert not result.json()['active']
        assert 'secret' not in result.text
    finally:
        if runtime.voice_lab:runtime.voice_lab.close()


def test_camera_network_calls_recheck_deadline_and_cancel(tmp_path):
    requests=[]
    transport=httpx.MockTransport(lambda req:(requests.append(req) or httpx.Response(200)))
    cancel=threading.Event()
    request=TalkbackRequest(parse_rtsp_connection('rtsp://u:p@192.0.2.1/video'),tmp_path/'a.wav','trap_warning','text',
                            cancel_event=cancel,deadline_monotonic=time.monotonic()+1)
    with httpx.Client(transport=transport) as raw:
        controlled=_ControlledClient(raw,request)
        controlled.get('http://192.0.2.1/capability')
        cancel.set()
        with pytest.raises(InterruptedError):controlled.get('http://192.0.2.1/audio')
        cancel.clear();request.deadline_monotonic=time.monotonic()-1
        with pytest.raises(TimeoutError):controlled.get('http://192.0.2.1/audio')
    assert len(requests)==1


def test_reserved_formal_worker_avoids_waiting_behind_other_test_cameras(voice):
    d=voice.get_dispatcher();a=voice._adapter_registry['fake'];a.gate=threading.Event()
    jobs=[d.submit('comfort',elevator=camera(str(i),f'192.0.2.{20+i}'),scope=f'lab:{i}',simulated=True)
          for i in range(3)]
    until=time.monotonic()+1
    while len(a.calls)<3 and time.monotonic()<until:time.sleep(.005)
    assert len(a.calls)==3
    start=time.monotonic()
    urgent=d.submit('trap_alarm',elevator=camera('urgent','192.0.2.99'),scope='formal:urgent')
    while len(a.calls)<4 and time.monotonic()-start<1:time.sleep(.005)
    assert len(a.calls)==4 and a.calls[-1][0]=='192.0.2.99'
    a.gate.set()
    assert finish(d,urgent)['status']=='sent'


def test_bounded_queue_replaces_test_with_alarm_and_rejects_more_low_priority(voice):
    d=VoiceDispatcher(voice,workers=1,max_pending=1)
    a=voice._adapter_registry['fake'];a.gate=threading.Event()
    try:
        d.submit('comfort',elevator=camera(),scope='block',simulated=True)
        assert a.started.wait(1)
        low=d.submit('comfort',elevator=camera('low','192.0.2.20'),scope='low',simulated=True)
        with pytest.raises(RuntimeError,match='voice_queue_full'):
            d.submit('comfort',elevator=camera('extra','192.0.2.21'),scope='extra',simulated=True)
        urgent=d.submit('trap_alarm',elevator=camera('urgent','192.0.2.22'),scope='formal:urgent')
        assert d.get(low['id'])['status']=='cancelled'
        a.gate.set()
        assert finish(d,urgent)['status']=='sent'
    finally:d.stop()


def test_reminders_limited_and_stop_cancels_pending_audio(voice):
    runtime=RuntimeContext(voice_service=voice);lab=VoiceLabService(runtime)
    try:
        s=lab.create(camera(),'camera_speaker',True,5)
        lab.trigger(s['id'],'trap_alarm')
        for _ in range(5):
            with lab.lock:lab.sessions[s['id']]['next_reminder']=time.monotonic()-1
            lab.tick()
        assert lab.get(s['id'])['reminder_count']==3
        lab.stop(s['id'])
        assert lab.sessions[s['id']]['next_reminder'] is None
        assert not lab.get(s['id'])['active']
    finally:lab.close()


def test_disabled_voice_cannot_be_enabled_by_simulation_and_stopped_service_cannot_restart(voice):
    voice.enabled=False
    runtime=RuntimeContext(voice_service=voice);lab=VoiceLabService(runtime)
    try:
        with pytest.raises(ValueError,match='voice_disabled'):lab.create(camera(),'camera_speaker')
        assert not voice._adapter_registry['fake'].calls
    finally:lab.close()
    voice.enabled=True
    voice.stop()
    with pytest.raises(RuntimeError,match='stopped'):voice.get_dispatcher()


def test_pending_cancellation_delivers_terminal_result_to_formal_callback(voice):
    d=VoiceDispatcher(voice,workers=1)
    a=voice._adapter_registry['fake'];a.gate=threading.Event();completed=[]
    try:
        d.submit('comfort',elevator=camera(),scope='block',simulated=True)
        assert a.started.wait(1)
        pending=d.submit('trap_alarm',elevator=camera('next','192.0.2.23'),scope='formal:next',on_complete=completed.append)
        d.cancel('formal:next')
        assert completed[0]['status']=='cancelled' and completed[0]['id']==pending['id']
        a.gate.set()
    finally:d.stop()


def test_urgent_alarm_interrupts_lower_priority_formal_comfort(voice):
    d=voice.get_dispatcher();a=voice._adapter_registry['fake'];a.gate=threading.Event()
    comfort=d.submit('comfort',elevator=camera(),scope='formal:office')
    assert a.started.wait(1)
    alarm=d.submit('trap_alarm',elevator=camera(),scope='formal:office')
    assert finish(d,comfort)['status']=='cancelled'
    a.gate.set()
    assert finish(d,alarm)['status']=='sent'
