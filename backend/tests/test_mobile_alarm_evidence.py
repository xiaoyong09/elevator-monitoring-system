"""Event-bound mobile screenshots; delayed evidence must not delay push or reopen a case."""
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.tests.test_project_access import env,login,OWNER
from backend.tests.test_project_notifications import configure,FakeSender
from backend.models.alarm import AlarmStatus
from backend.services.mobile_alarm_evidence import mobile_evidence,evidence_path
from backend.services.project_notifications import ProjectNotificationWorker,WeComSender


def image_file(env,name='trigger.jpg'):
    folder=env.root/'logs/alarms';folder.mkdir(parents=True,exist_ok=True)
    path=folder/name;path.write_bytes(b'test-only-image-bytes')
    return 'logs/alarms/'+name


def test_alarm_push_does_not_wait_for_picture_and_detail_refreshes_frozen_image(env):
    configure(env)
    alarm=env.db.get_alarm('alarm-ea')
    alarm.extra_data={'event_sample':{'available':True,'paired':True,'captured_at':'2026-12-06T17:24:52','frame_id':52},
        'post_processing':{'status':'queued'}}
    env.db.save_alarm(alarm)
    sender=FakeSender();worker=ProjectNotificationWorker(env.store,sender)
    assert worker.run_once() and sender.calls  # No image exists yet.
    assert not sender.calls[0][2]['images'] or sender.calls[0][2]['images']=='[]'
    client,headers=login(env)
    before=client.get('/api/access/alarms/alarm-ea').json()
    assert before['evidence']['status']=='pending' and before['image_count']==0
    # Staff can claim immediately; late media arrives on an older object.
    assert client.post('/api/access/alarms/alarm-ea/actions',headers=headers,json={'action':'accept','version':0}).status_code==200
    alarm.images=[image_file(env)]
    alarm.extra_data['snapshot_capture']={'success':True,'paired':True,'captured_at':'2026-12-06T17:24:52',
        'saved_at':'2026-12-06T17:25:10','frame_id':52,'source':'decision_frame_at_trigger'}
    alarm.extra_data['post_processing']={'status':'completed'}
    env.db.save_alarm(alarm)
    response=client.get('/api/access/alarms/alarm-ea/evidence')
    evidence=response.json()
    assert evidence['status']=='ready' and evidence['available_count']==1
    assert evidence['images'][0]['captured_at']=='2026-12-06T17:24:52'
    assert evidence['images'][0]['paired'] and evidence['images'][0]['kind']=='trigger'
    assert 'no-store' in response.headers['cache-control']
    assert client.get(evidence['images'][0]['url']).content==b'test-only-image-bytes'
    assert env.db.get_alarm('alarm-ea').status==AlarmStatus.HANDLING


def test_context_frames_have_their_own_capture_times_and_are_not_paired_trigger(env):
    alarm=env.db.get_alarm('alarm-ea')
    primary=image_file(env);context=image_file(env,'before.png')
    alarm.images=[primary,context]
    alarm.extra_data={'snapshot_capture':{'success':True,'paired':True,'captured_at':'2026-12-06T17:24:52','frame_id':9},
        'evidence_frames':[{'path':context,'captured_at':'2026-12-06T17:24:49','offset_seconds':-3}]}
    env.db.save_alarm(alarm);client,_=login(env)
    data=client.get('/api/access/alarms/alarm-ea/evidence').json()
    assert data['images'][0]['kind']=='trigger' and data['images'][0]['paired']
    assert data['images'][1]['kind']=='context' and data['images'][1]['paired'] is False
    assert data['images'][1]['captured_at']=='2026-12-06T17:24:49' and data['images'][1]['offset_seconds']==-3
    assert client.get(data['images'][1]['url']).headers['content-type']=='image/png'
    assert primary not in json.dumps(data) and context not in json.dumps(data)


def test_auxiliary_only_frames_are_never_called_trigger_pictures(env):
    alarm=env.db.get_alarm('alarm-ea');reference=image_file(env,'context.jpg')
    alarm.images=[reference]
    alarm.extra_data={'snapshot_capture':{'success':False,'reason':'frozen_trigger_frame_unavailable'},
        'evidence_frames':[{'path':reference,'captured_at':'2026-12-06T17:24:49','offset_seconds':-3}]}
    env.db.save_alarm(alarm);client,_=login(env)
    data=client.get('/api/access/alarms/alarm-ea/evidence').json()
    assert data['status']=='ready' and data['capture']['success'] is False
    assert data['images'][0]['kind']=='context' and data['images'][0]['paired'] is False


def test_old_images_with_no_capture_metadata_are_explicitly_unverified(env):
    alarm=env.db.get_alarm('alarm-ea');alarm.images=[image_file(env)]
    env.db.save_alarm(alarm);client,_=login(env)
    item=client.get('/api/access/alarms/alarm-ea/evidence').json()['images'][0]
    assert item['kind']=='unverified' and item['captured_at'] is None and item['paired'] is False


def test_legacy_latest_frame_fallback_is_not_labelled_alarm_time(env):
    alarm=env.db.get_alarm('alarm-ea');alarm.images=[image_file(env)]
    alarm.extra_data={'snapshot_capture':{'success':True,'source':'latest_frame_fallback','saved_at':'2026-12-06T18:00:00'}}
    env.db.save_alarm(alarm);client,_=login(env)
    item=client.get('/api/access/alarms/alarm-ea/evidence').json()['images'][0]
    assert item['kind']=='unverified' and item['captured_at'] is None and item['paired'] is False


def test_missing_file_is_not_substituted_with_latest_picture_and_can_reappear(env):
    alarm=env.db.get_alarm('alarm-ea');alarm.images=['logs/alarms/later.jpg']
    env.db.save_alarm(alarm);client,_=login(env)
    data=client.get('/api/access/alarms/alarm-ea/evidence').json()
    assert data['status']=='missing' and data['images'][0]['url'] is None
    assert client.get('/api/access/alarms/alarm-ea/images/0').status_code==404
    image_file(env,'later.jpg')
    ready=client.get('/api/access/alarms/alarm-ea/evidence').json()
    assert ready['status']=='ready' and ready['images'][0]['revision']
    url=ready['images'][0]['url']
    (env.root/'logs/alarms/later.jpg').write_bytes(b'new-image-content')
    assert client.get('/api/access/alarms/alarm-ea/evidence').json()['images'][0]['url']!=url


def test_evidence_endpoints_recheck_project_permission_and_session(env):
    alarm=env.db.get_alarm('alarm-ea');alarm.images=[image_file(env)];env.db.save_alarm(alarm)
    client,_=login(env);bob,_=login(env,'bob')
    assert bob.get('/api/access/alarms/alarm-ea/evidence').status_code==404
    data=client.get('/api/access/alarms/alarm-ea/evidence').json()
    env.store.remove_membership(env.users['alice']['id'],env.a,'owner')
    assert client.get('/api/access/alarms/alarm-ea/evidence').status_code==404
    assert client.get(data['images'][0]['url']).status_code==404
    anonymous=TestClient(env.app)
    assert anonymous.get('/api/access/alarms/alarm-ea/evidence').status_code==401
    assert anonymous.get(data['images'][0]['url']).status_code==401


@pytest.mark.parametrize('reference',['../../secret.jpg','https://example.com/a.jpg','data:image/jpeg;base64,a','logs/alarms/script.svg'])
def test_manifest_never_offers_unsafe_media_reference(env,reference):
    alarm=env.db.get_alarm('alarm-ea');alarm.images=[reference];env.db.save_alarm(alarm)
    client,_=login(env)
    evidence=client.get('/api/access/alarms/alarm-ea/evidence').json()
    assert evidence['status']=='missing' and evidence['images'][0]['url'] is None
    assert reference not in json.dumps(evidence)
    assert client.get('/api/access/alarms/alarm-ea/images/0').status_code==404


def test_failure_reason_does_not_leak_local_path_or_exception(env):
    alarm=env.db.get_alarm('alarm-ea')
    alarm.extra_data={'snapshot_capture':{'success':False,'reason':'snapshot_save_failed:C:/secret/password-token'},
        'post_processing':{'status':'failed','error':'exception-with-secret'}}
    env.db.save_alarm(alarm);client,_=login(env)
    data=client.get('/api/access/alarms/alarm-ea/evidence').json()
    assert data['status']=='failed' and data['reason']=='snapshot_save_failed'
    assert 'password-token' not in json.dumps(data) and 'exception-with-secret' not in json.dumps(data)


def test_malformed_legacy_metadata_does_not_break_mobile_detail(env):
    with env.db._get_connection(write=True) as conn:
        conn.execute("UPDATE alarms SET images=?,extra_data=? WHERE id='alarm-ea'",(json.dumps([{},1,None]),json.dumps({'snapshot_capture':[],'event_video':[]})))
    client,_=login(env)
    response=client.get('/api/access/alarms/alarm-ea')
    assert response.status_code==200 and response.json()['evidence']['available_count']==0


def test_message_opens_authorized_detail_without_uploading_private_images(monkeypatch):
    monkeypatch.setenv('TEST_WECOM_SECRET','test-secret-not-real');requests=[]
    def transport(request):
        requests.append(request)
        if request.url.path.endswith('gettoken'):return httpx.Response(200,json={'access_token':'token','expires_in':7200})
        body=json.loads(request.content)
        assert '现场图片' in body['textcard']['description']
        assert body['textcard']['url']=='https://example.com/m?alarm=alarm-a'
        assert body['msgtype']=='textcard' and 'media_id' not in body
        assert 'logs/alarms/private.jpg' not in request.content.decode()
        return httpx.Response(200,json={'errcode':0,'msgid':'mock-id'})
    sender=WeComSender(httpx.Client(transport=httpx.MockTransport(transport)))
    result=sender.send({'corp_id':'c','agent_id':'1','secret_env':'TEST_WECOM_SECRET','public_base_url':'https://example.com'},
        {'provider_user_id':'alice'},{'id':'alarm-a','alarm_type':'trap','elevator_name':'A','location':'A','occurred_at':'now','images':'["logs/alarms/private.jpg"]'})
    sender.close()
    assert result['status']=='provider_accepted' and len(requests)==2
