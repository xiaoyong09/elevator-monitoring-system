"""Loopback ISAPI regression in frozen apps; never contacts or plays on a camera."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import tempfile
import threading
import time
import wave

from backend.services.camera_talkback import HikvisionISAPITalkbackAdapter, TalkbackRequest, CameraConnectionInfo


def run():
    state=dict(audio_calls=0, closes=0, arrival_times=[], sizes=[])
    uploaded=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        protocol_version='HTTP/1.1'
        def log_message(self,*args):pass
        def reply(self, body=b'<ok/>'):
            try:
                self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
            except OSError:pass
        def do_GET(self):
            self.reply(b'<TwoWayAudio><audioCompressionType>G.711alaw</audioCompressionType><audioSamplingRate>8</audioSamplingRate></TwoWayAudio>')
        def do_PUT(self):
            if '/open' in self.path:self.reply(b'<Session><sessionId>offline</sessionId></Session>')
            elif '/close' in self.path:state['closes']+=1;self.reply()
            else:
                state['audio_calls']+=1
                remaining=int(self.headers.get('Content-Length',0));total=0
                while remaining:
                    body=self.rfile.read(min(320,remaining))
                    if not body:break
                    total+=len(body);remaining-=len(body);state['arrival_times'].append(time.monotonic())
                state['sizes'].append(total);uploaded.set()
                time.sleep(1.2);self.reply()
    class QuietServer(ThreadingHTTPServer):
        def handle_error(self,*args):pass  # expected disconnects during cancellation
    server=QuietServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with tempfile.TemporaryDirectory(prefix='voice-loopback-check-') as folder:
            path=Path(folder)/'silence.wav'
            with wave.open(str(path),'wb') as stream:
                stream.setparams((1,2,8000,0,'NONE','not compressed'));stream.writeframes(b'\0\0'*3200)
            def request(cancel=None):
                return TalkbackRequest(CameraConnectionInfo('127.0.0.1','local','fake',candidate_http_ports=[server.server_port]),
                    path,'test','loopback only',timeout_seconds=2,cancel_event=cancel or threading.Event(),
                    deadline_monotonic=time.monotonic()+10)
            result=HikvisionISAPITalkbackAdapter().deliver(request())
            assert result.accepted and state['sizes']==[4160] and state['audio_calls']==1
            assert result.details['schema_version']==1 and result.details['upload_complete']
            assert result.details['response_headers_received'] and result.details['response_body_complete']
            assert result.details['http_status']==200 and result.details['outcome']=='sent'
            span=state['arrival_times'][-1]-state['arrival_times'][0]
            assert span>.3 and result.details['upload_response_ms']>1400
            uploaded.clear();cancel=threading.Event();cancel_result=[]
            worker=threading.Thread(target=lambda:cancel_result.append(HikvisionISAPITalkbackAdapter().deliver(request(cancel))))
            worker.start();assert uploaded.wait(4)
            started=time.monotonic();cancel.set();worker.join(timeout=2)
            cancellation_ms=round((time.monotonic()-started)*1000,2)
            assert not worker.is_alive() and cancel_result[0].status=='cancelled' and state['closes']==2
            assert cancel_result[0].details['bytes_offered']>0 and cancel_result[0].details['close_succeeded']
            diagnostics=check_diagnostic_cases(path)
            return dict(passed=True,local_simulator_only=True,actual_camera_audio_verified=False,
                audio_data_paced=True,full_payload_bytes=4160,delayed_response_kept_open=True,
                arrival_span_ms=round(span*1000,2),cancellation_ms=cancellation_ms,
                cancelled_socket_and_session_closed=True,no_unconfirmed_replay=True,
                diagnostics=diagnostics)
    finally:server.shutdown();server.server_close();thread.join(timeout=2)


def check_diagnostic_cases(audio_path):
    """Verify the new evidence schema inside the shipped frozen executable."""
    reports=[]
    for mode in ('no_headers','unfinished_body','device_rejected'):
        stop=threading.Event()
        state=dict(uploads=0,closes=0)
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.1'
            def log_message(self,*args):pass
            def reply(self, body=b'<ok/>'):
                try:
                    self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
                except OSError:pass
            def do_GET(self):self.reply(b'<Channel><audioCompressionType>alaw</audioCompressionType></Channel>')
            def do_PUT(self):
                if '/open' in self.path:self.reply(b'<Session><sessionId>offline</sessionId></Session>');return
                if '/close' in self.path:state['closes']+=1;self.reply();return
                state['uploads']+=1
                self.rfile.read(int(self.headers.get('Content-Length',0)))
                if mode=='device_rejected':
                    self.reply(b'<ResponseStatus><statusCode>4</statusCode></ResponseStatus>');return
                if mode=='unfinished_body':
                    self.send_response(200);self.send_header('Content-Length','100');self.end_headers()
                    self.wfile.write(b'<ok');self.wfile.flush()
                stop.wait(3)
        class QuietServer(ThreadingHTTPServer):
            def handle_error(self,*args):pass
        server=QuietServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=lambda:server.serve_forever(poll_interval=.05),daemon=True);thread.start()
        try:
            request=TalkbackRequest(CameraConnectionInfo('127.0.0.1','local','fake',candidate_http_ports=[server.server_port]),
                audio_path,'test','loopback only',timeout_seconds=2,cancel_event=threading.Event(),
                deadline_monotonic=time.monotonic()+1.3)
            result=HikvisionISAPITalkbackAdapter().deliver(request)
            trace=result.details
            assert not result.accepted and state['uploads']==1 and state['closes']==1
            assert trace['upload_complete'] and trace['bytes_offered']==trace['payload_bytes']==4160
            assert trace['close_succeeded']
            if mode=='device_rejected':
                assert result.status=='delivery_failed' and trace['device_status_code']==4
            else:
                assert result.status=='unconfirmed' and trace['outcome']=='unconfirmed'
                assert trace['response_headers_received']==(mode=='unfinished_body')
                assert not trace['response_body_complete']
                if mode=='unfinished_body':assert trace['http_status']==200 and trace['response_body_bytes']==3
            reports.append(dict(case=mode,passed=True,status=result.status,transport=trace,no_replay=True))
        finally:
            stop.set();server.shutdown();server.server_close();thread.join(timeout=2)
    return reports
