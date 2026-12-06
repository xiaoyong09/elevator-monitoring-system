"""Loopback evidence for no headers, unfinished bodies, rejects and cancellation."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
import time

import pytest

from backend.services.camera_talkback import HikvisionISAPITalkbackAdapter, TalkbackRequest, CameraConnectionInfo
from backend.services.voice_transport_diagnostics import public_transport
from backend.tests.test_voice_feedback_dec04 import wave_file
from backend.tests.test_voice_lab import voice, camera, finish


@contextmanager
def camera_server(mode='no_headers'):
    done=threading.Event();uploaded=threading.Event();data=dict(uploads=0,closes=0)
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*args):pass
        def reply(self, body=b'<ok/>',code=200):
            try:
                self.send_response(code);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            except OSError:pass
        def do_GET(self):self.reply(b'<Channel><audioCompressionType>alaw</audioCompressionType></Channel>')
        def do_PUT(self):
            if '/open' in self.path:
                self.reply(b'<Session><sessionId>local-only-secret</sessionId></Session>');return
            if '/close' in self.path:
                data['closes']+=1;self.reply(code=500 if mode=='close_failed' else 200);return
            data['uploads']+=1
            remaining=int(self.headers.get('Content-Length',0));total=0
            while remaining:
                chunk=self.rfile.read(min(320,remaining))
                if not chunk:break
                remaining-=len(chunk);total+=len(chunk)
            data['bytes']=total;uploaded.set()
            if mode=='no_headers':done.wait(4)
            elif mode=='open_body':
                self.send_response(200);self.send_header('Content-Length','100');self.end_headers()
                self.wfile.write(b'<ok');self.wfile.flush();done.wait(4)
            elif mode=='reject_xml':self.reply(b'<ResponseStatus><statusCode>4</statusCode><statusString>secret-device-error</statusString></ResponseStatus>')
            elif mode=='reject_json':self.reply(b'{"statusCode":4,"error":"secret-device-error"}')
            elif mode=='unauthorized':self.reply(b'private-auth-error',code=403)
            elif mode=='oversized':self.reply(b'a'*70000)
            else:self.reply(b'<ResponseStatus><statusCode>1</statusCode></ResponseStatus>')
    class QuietServer(ThreadingHTTPServer):
        def handle_error(self,*args):pass  # expected disconnects on cancellation
    server=QuietServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=lambda:server.serve_forever(poll_interval=.05),daemon=True);thread.start()
    try:yield server.server_port,data,uploaded
    finally:done.set();server.shutdown();server.server_close();thread.join(timeout=1)


def request(port,path,progress=None,cancel=None,budget=.8):
    return TalkbackRequest(CameraConnectionInfo('127.0.0.1','local-user','secret-password',candidate_http_ports=[port]),
        path,'test','test',timeout_seconds=1,deadline_monotonic=time.monotonic()+budget,
        cancel_event=cancel or threading.Event(),progress_callback=progress)


@pytest.mark.parametrize('mode,headers',[('no_headers',False),('open_body',True)])
def test_full_audio_without_complete_ack_is_unconfirmed_and_keeps_progress(tmp_path,mode,headers):
    path=wave_file(tmp_path/'a.wav',seconds=.08);progress=[]
    with camera_server(mode) as (port,data,_):
        result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,progress.append))
        assert result.status=='unconfirmed' and not result.accepted
        t=result.details
        assert t['upload_complete'] and t['bytes_offered']==t['payload_bytes']==1600
        assert t['response_headers_received'] is headers and not t['response_body_complete']
        assert t['close_succeeded'] and t['close_completed_ms']>=t['close_started_ms']
        assert data['uploads']==1 and data['closes']==1
        assert t['interrupted_stage']==('reading_response_body' if headers else 'waiting_response_headers')
        if headers: assert t['http_status']==200 and t['response_body_bytes']==3
        assert any(p['upload_complete'] and p.get('outcome') is None for p in progress)
        encoded=json.dumps(progress+[result.to_dict()])
        assert 'secret-password' not in encoded and 'local-only-secret' not in encoded and '127.0.0.1' not in encoded


def test_active_job_exposes_headers_before_response_body_finishes(tmp_path):
    path=wave_file(tmp_path/'a.wav',seconds=.08);seen=threading.Event();cancel=threading.Event();progress=[];results=[]
    def callback(t):
        progress.append(t)
        if t['response_headers_received']:seen.set()
    with camera_server('open_body') as (port,data,_):
        req=request(port,path,callback,cancel,budget=3)
        thread=threading.Thread(target=lambda:results.append(HikvisionISAPITalkbackAdapter().deliver(req)))
        thread.start();assert seen.wait(2)
        assert thread.is_alive() and any(p.get('http_status')==200 for p in progress)
        cancel.set();thread.join(timeout=1)
        assert not thread.is_alive() and results[0].status=='cancelled'
        assert results[0].details['response_headers_received'] and data['closes']==1


def test_deadline_during_partial_upload_retains_submitted_bytes(tmp_path):
    path=wave_file(tmp_path/'a.wav',seconds=2)
    with camera_server() as (port,data,_):
        result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,budget=.3))
        assert result.status=='unconfirmed'
        assert 0<result.details['bytes_offered']<result.details['payload_bytes']
        assert not result.details['upload_complete'] and result.details['interrupted_stage']=='uploading'
        assert result.details['close_succeeded']


@pytest.mark.parametrize('mode',['reject_xml','reject_json','unauthorized'])
def test_explicit_device_rejection_never_claims_sent_or_retries(tmp_path,mode):
    path=wave_file(tmp_path/'a.wav',seconds=.08)
    with camera_server(mode) as (port,data,_):
        result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,budget=2))
        assert result.status=='delivery_failed' and not result.accepted
        assert result.details['reason_code']=='device_rejected' and data['uploads']==1
        assert result.details['response_body_complete'] and result.details['close_succeeded']
        if mode!='unauthorized':assert result.details['device_status_code']==4
        assert 'secret-device-error' not in json.dumps(result.to_dict())


def test_acknowledged_and_cleanup_failure_are_separate_observations(tmp_path):
    path=wave_file(tmp_path/'a.wav',seconds=.08)
    with camera_server('close_failed') as (port,data,_):
        result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,budget=2))
        assert result.accepted and result.details['response_body_complete']
        assert result.details['device_status_code']==1 and not result.details['close_succeeded']
        assert result.details['close_http_status']==500


def test_bounded_response_retains_evidence_without_echoing_body(tmp_path):
    path=wave_file(tmp_path/'a.wav',seconds=.08)
    with camera_server('oversized') as (port,data,_):
        result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,budget=2))
        assert result.status=='unconfirmed' and result.details['http_status']==200
        assert result.details['reason_code']=='response_too_large' and data['uploads']==1
        assert result.details['response_body_bytes']<=65536


def test_no_connection_or_pre_send_deadline_is_not_an_upload(tmp_path):
    path=wave_file(tmp_path/'a.wav',seconds=.08)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,budget=2))
    assert result.status=='delivery_failed' and not result.details['audio_submission_started']
    assert result.details['reason_code'] in {'connection_failed','connection_timeout'}
    result=HikvisionISAPITalkbackAdapter().deliver(request(port,path,budget=-1))
    assert result.status=='expired' and result.details['bytes_offered']==0


def test_dispatcher_retains_progress_on_adapter_exception_and_callback_result(voice):
    captured=[]
    def fail(req):
        req.progress_callback(dict(schema_version=1,clock='delivery_start',stage='waiting_response_headers',
            audio_submission_started=True,upload_complete=True,bytes_offered=800,payload_bytes=800,
            codec='alaw',sample_rate_hz=8000,private_url='rtsp://secret@private'))
        raise TimeoutError('secret@private')
    voice._adapter_registry['fake'].deliver=fail
    dispatcher=voice.get_dispatcher()
    job=dispatcher.submit('trap_alarm',elevator=camera(),on_complete=captured.append)
    result=finish(dispatcher,job)
    assert result['status']=='unconfirmed' and result['transport']['upload_complete']
    assert result['delivery_ms'] is not None and not result['accepted']
    assert result['first_audio_ms'] is None and result['playback_complete'] is None
    assert 'secret' not in json.dumps(result) and 'private' not in json.dumps(result)
    deadline=time.monotonic()+1
    while not captured and time.monotonic()<deadline:time.sleep(.005)
    assert captured[0]['transport']['bytes_offered']==800


def test_dispatcher_updates_inflight_diagnostics_and_leaves_human_evidence_independent(voice):
    from backend.services.voice_lab_service import VoiceLabService
    from backend.runtime_context import RuntimeContext
    entered=threading.Event();release=threading.Event()
    def deliver(req):
        req.progress_callback(dict(schema_version=1,stage='reading_response_body',clock='delivery_start',
            upload_complete=True,audio_submission_started=True,bytes_offered=100,payload_bytes=100,
            response_headers_received=True,http_status=200,response_body_complete=False))
        entered.set();release.wait(1)
        return dict(status='unconfirmed',accepted=False,details=dict(reason_code='response_body_timeout'))
    voice._adapter_registry['fake'].deliver=deliver
    dispatcher=voice.get_dispatcher();lab=VoiceLabService(RuntimeContext(voice_service=voice))
    try:
        session=lab.create(camera(),'camera_speaker');job=lab.trigger(session['id'],'comfort')['jobs'][0]
        assert entered.wait(1)
        assert dispatcher.get(job['id'])['transport']['http_status']==200
        assert dispatcher.get(job['id'])['status']=='sending'
        release.set();finish(dispatcher,job)
        result=lab.confirm(session['id'],job['id'],True,1000,True,'clear','完整听到')
        saved=result['jobs'][0]
        assert saved['status']=='unconfirmed' and not saved['accepted'] and saved['playback_complete']
        assert saved['transport']['upload_complete'] and not saved['transport']['response_body_complete']
    finally:release.set();lab.close()


def test_transport_allowlist_rejects_non_numeric_or_secret_fields():
    assert public_transport(dict(codec={'unsafe':'secret'},stage='rtsp://private',http_status=float('nan'),
        response_body='secret',private_path='private',bytes_offered=-3))=={}
