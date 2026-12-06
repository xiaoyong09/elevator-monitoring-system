"""Verify packaged office routes without monitoring cameras or playing audio."""
import json
import time
from urllib.request import Request
from urllib.error import HTTPError


def check(base, opener, token):
    def request(path, method='GET', body=None, auth=True):
        headers={'Content-Type':'application/json'}
        if auth: headers['X-Operator-Token']=token
        item=Request(base+path,method=method,headers=headers,
                     data=json.dumps(body).encode() if body is not None else None)
        with opener.open(item,timeout=20) as response: return response.status,json.load(response)
    device=None; session=None
    before=request('/api/alarms')[1]
    try:
        _,device=request('/api/elevators','POST',dict(name='办公室安装自检虚拟设备',
            rtsp_url='rtsp://192.0.2.1/verification-no-connect',has_audio=False))
        root='/api/elevators/'+device['id']+'/smoking'
        state=request(root)[1]
        assert state['settings']['mode']=='off' and state['model']['available']
        try:request(root+'/settings','PUT',{'mode':'observe'},auth=False);raise AssertionError('write auth missing')
        except HTTPError as exc:assert exc.code==401
        assert request(root+'/settings','PUT',{'mode':'observe'})[1]['settings']['mode']=='observe'
        try:request(root+'/settings','PUT',{'mode':'voice'});raise AssertionError('review gate missing')
        except HTTPError as exc:assert exc.code==422
        assert request(root+'/events')[1]['items']==[]
        request('/api/config','PUT',{'enable_voice':True})
        _,session=request('/api/voice-lab/sessions','POST',dict(elevator_id=device['id'],
            target='local_speaker',confirmed_test_device=True))
        path='/api/voice-lab/sessions/'+session['id']
        request(path+'/events','POST',dict(event='smoking',prepare=True))
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            current=request(path)[1]
            if current['jobs'] and current['jobs'][0]['status'] in {'ready','failed','expired'}:break
            time.sleep(.1)
        assert current['jobs'][0]['status']=='ready'
        assert not current['production_alarm_created'] and not current['work_order_created'] and not current['push_sent']
        assert request('/api/alarms')[1]==before
        return dict(passed=True, default_smoking_off=True, bundled_smoking_model_available=True,
            write_auth_checked=True, silent_mode_saved=True, auto_voice_review_gate_checked=True,
            voice_lab_smoking_preparation_passed=True, actual_audio_played=False,
            camera_connection_attempted=False, business_alarm_created=False)
    finally:
        if session:request('/api/voice-lab/sessions/'+session['id'],'DELETE')
        if device:request('/api/elevators/'+device['id'],'DELETE')
        request('/api/config','PUT',{'enable_voice':False})
