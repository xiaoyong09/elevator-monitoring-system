"""Local simulated camera exercises sockets, pacing, delayed response and cancellation."""
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import math
from pathlib import Path
import threading
import time
import wave

import httpx
import numpy as np
import pytest

from backend.services.camera_talkback import (HikvisionISAPITalkbackAdapter, TalkbackRequest,
    CameraConnectionInfo, _ControlledClient, _PacedAudio)
from backend.services.voice_lab_service import VoiceLabService
from backend.runtime_context import RuntimeContext
from backend.tests.test_voice_lab import voice, camera, finish


@contextmanager
def simulated_camera(response_delay=1.2):
    data=dict(chunks=[],closed=False, audio_calls=0)
    uploaded=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*args):pass
        def respond(self,body=b'<ok/>',code=200):
            try:
                self.send_response(code);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            except (OSError,ConnectionError):pass
        def do_GET(self):
            self.respond(b'<TwoWayAudio><audioCompressionType>G.711alaw</audioCompressionType><audioSamplingRate>8</audioSamplingRate></TwoWayAudio>')
        def do_PUT(self):
            if '/open' in self.path:
                data['opened']=time.monotonic();self.respond(b'<TwoWayAudioSession><sessionId>local-only</sessionId></TwoWayAudioSession>')
            elif '/close' in self.path:
                data['closed']=True;data['closed_at']=time.monotonic();self.respond()
            elif '/audioData' in self.path:
                data['audio_calls']+=1
                remaining=int(self.headers['Content-Length']);body=bytearray()
                while remaining:
                    chunk=self.rfile.read(min(320,remaining))
                    if not chunk:break
                    body.extend(chunk);remaining-=len(chunk);data['chunks'].append(time.monotonic())
                data['body']=bytes(body);uploaded.set()
                time.sleep(response_delay)
                data['response_at']=time.monotonic();self.respond()
            else:self.respond(code=404)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:yield server.server_address[1],data,uploaded
    finally:server.shutdown();server.server_close();thread.join(timeout=2)


def wave_file(path,seconds=.4,rate=8000):
    samples=(np.sin(np.arange(int(rate*seconds))*2*math.pi*400/rate)*5000).astype('<i2')
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,rate,0,'NONE','not compressed'));stream.writeframes(samples.tobytes())
    return path


def request_for(port,path,cancel=None):
    return TalkbackRequest(connection=CameraConnectionInfo(host='127.0.0.1',username='local',password='fake',
        candidate_http_ports=[port]),audio_path=path,text='local test',preset_key='test',timeout_seconds=2,
        deadline_monotonic=time.monotonic()+10,cancel_event=cancel or threading.Event())


def test_real_local_socket_keeps_audio_request_until_delayed_response(tmp_path):
    path=wave_file(tmp_path/'audio.wav')
    with simulated_camera() as (port,data,uploaded):
        result=HikvisionISAPITalkbackAdapter().deliver(request_for(port,path))
        assert result.accepted and result.status=='delivered'
        assert result.details['paced_upload'] and result.details['codec']=='alaw'
        assert data['audio_calls']==1 and data['closed_at']>=data['response_at']
        assert len(data['body'])==4160  # .4s source + .12s leading silence, 8k G711.
        span=data['chunks'][-1]-data['chunks'][0]
        assert .35 < span < 1.5
        assert result.details['upload_response_ms']>=1400
        assert result.details['playback_hold_seconds']==0


def test_cancel_interrupts_open_response_and_closes_before_next_job(tmp_path):
    path=wave_file(tmp_path/'audio.wav',seconds=.1);cancel=threading.Event()
    with simulated_camera(response_delay=2) as (port,data,uploaded):
        result=[]
        thread=threading.Thread(target=lambda:result.append(HikvisionISAPITalkbackAdapter().deliver(request_for(port,path,cancel))))
        thread.start();assert uploaded.wait(3)
        started=time.monotonic();cancel.set();thread.join(timeout=1)
        assert not thread.is_alive() and time.monotonic()-started<.7
        assert result[0].status=='cancelled' and data['closed'] and data['audio_calls']==1


def test_controlled_client_preserves_duration_timeout_and_bounds_by_deadline():
    captured=[]
    def handle(request):captured.append(request.extensions['timeout']);return httpx.Response(200)
    control=TalkbackRequest(CameraConnectionInfo('example'),Path('test'),'', '',
        deadline_monotonic=time.monotonic()+20,cancel_event=threading.Event())
    with httpx.Client(transport=httpx.MockTransport(handle)) as raw:
        _ControlledClient(raw,control).put('http://example/audioData',timeout=httpx.Timeout(connect=2,read=18,write=2,pool=2))
    assert captured[0]['read']==18 and captured[0]['connect']==2


def test_codec_selection_uses_active_codec_and_rejects_mismatched_rate():
    adapter=HikvisionISAPITalkbackAdapter();payloads=[('alaw',b'a'),('ulaw',b'u'),('pcm16le',b'p')]
    xml='<Channel><audioCompressionType opt="G.711alaw,G.711ulaw">G.711alaw</audioCompressionType><audioSamplingRate>8000</audioSamplingRate></Channel>'
    assert adapter._prioritize_payloads(payloads,xml)==[('alaw',b'a')]
    assert adapter._prioritize_payloads(payloads,xml.replace('8000','16000'))==[]
    assert adapter._prioritize_payloads(payloads,xml.replace('>G.711alaw<','>AAC<'))==[]


def test_resampling_preserves_duration_and_unsigned_silence(tmp_path):
    adapter=HikvisionISAPITalkbackAdapter()
    path=wave_file(tmp_path/'tone.wav',seconds=1,rate=24000)
    pcm=adapter._read_pcm_mono_8k(path)
    assert abs(len(pcm)/16000-1)<.001
    with wave.open(str(tmp_path/'unsigned.wav'),'wb') as stream:
        stream.setparams((1,1,8000,0,'NONE','not compressed'));stream.writeframes(b'\x80'*800)
    assert set(adapter._read_pcm_mono_8k(tmp_path/'unsigned.wav'))=={0}


def test_same_lab_session_alarm_preempts_smoking_but_other_lab_cannot(voice):
    dispatcher=voice.get_dispatcher();adapter=voice._adapter_registry['fake'];adapter.gate=threading.Event()
    smoke=dispatcher.submit('smoking',elevator=camera(),simulated=True,scope='lab:one')
    assert adapter.started.wait(1)
    unrelated=dispatcher.submit('trap_alarm',elevator=camera(),simulated=True,scope='lab:two')
    assert not dispatcher.jobs[smoke['id']]['cancel'].is_set()
    alarm=dispatcher.submit('trap_alarm',elevator=camera(),simulated=True,scope='lab:one')
    assert finish(dispatcher,smoke)['status']=='cancelled'
    adapter.gate.set();assert finish(dispatcher,alarm)['status']=='sent'
    assert dispatcher.jobs[smoke['id']]['public']['preempted_by_event']=='trap_alarm'


def test_long_audio_gets_playback_budget_after_short_queue_budget(voice,tmp_path):
    wave_path=wave_file(tmp_path/'long.wav',seconds=18)
    voice._camera_audio_renderer.render=lambda **kwargs:str(wave_path)
    requests=[]
    def deliver(request):
        requests.append(request);return dict(accepted=True,status='delivered',details={})
    voice._adapter_registry['fake'].deliver=deliver
    dispatcher=voice.get_dispatcher();job=dispatcher.submit('trap_alarm',elevator=camera())
    result=finish(dispatcher,job)
    assert result['status']=='sent' and result['audio_duration_ms']==18000
    assert result['delivery_budget_ms']==26000 and requests[0].deadline_monotonic-time.monotonic()>24


def test_partial_audio_feedback_cannot_be_mistaken_for_full_playback(voice):
    lab=VoiceLabService(RuntimeContext(voice_service=voice))
    try:
        session=lab.create(camera(),'camera_speaker')
        job=lab.trigger(session['id'],'comfort')['jobs'][0];finish(voice.get_dispatcher(),job)
        result=lab.confirm(session['id'],job['id'],True,500,False,'stuttering','仅前半句')
        assert result['jobs'][0]['audible_confirmed'] and result['jobs'][0]['playback_complete'] is False
        assert result['jobs'][0]['feedback_note']=='仅前半句'
    finally:lab.close()
