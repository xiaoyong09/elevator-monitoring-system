"""Frozen offline process/model/TTS checks. Never plays or sends audio."""
from pathlib import Path
import hashlib
import json
import multiprocessing
import time

import numpy as np
from backend.core.smoking_detector import smoking_worker
from backend.services.voice_service import VoiceService
from backend.services.voice_dispatcher import TERMINAL
from scripts.video_pilot_release import RELEASE


def run(resources, runtime):
    resources, runtime = Path(resources), Path(runtime)
    output = runtime/'logs/video-only/office-self-check.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    report = dict(release=RELEASE, passed=False, scope='frozen_offline_not_field_accuracy_or_real_audio',
                  audio_played=False, network_camera_contacted=False)
    process = None
    voice = None
    try:
        model = resources/'assets/models/smoking/smoking.onnx'
        expected = json.loads((model.parent/'source.json').read_text(encoding='utf-8'))['sha256']
        assert hashlib.sha256(model.read_bytes()).hexdigest() == expected
        context = multiprocessing.get_context('spawn')
        incoming, outgoing = context.Queue(maxsize=1), context.Queue(maxsize=1)
        process = context.Process(target=smoking_worker, args=(incoming, outgoing), daemon=True)
        process.start()
        incoming.put(dict(source_time=time.time(), model_path=str(model), model_revision=expected,
            frame=np.zeros((360,640,3),np.uint8), confidence=.65,
            people=[dict(track_id=1,box=dict(x=100,y=50,width=100,height=250))]))
        result = outgoing.get(timeout=30)
        assert not result.get('error') and result['detections'] == []
        assert result['model_sha256'] == expected
        report['smoking_process'] = dict(passed=True, **result)
        process.terminate(); process.join(timeout=5)
        incoming.cancel_join_thread(); incoming.close()
        outgoing.cancel_join_thread(); outgoing.close()
        voice = VoiceService(enabled=True, engine='pyttsx3')
        dispatcher = voice.get_dispatcher()
        checks = []
        for index in range(2):
            job = dispatcher.submit('smoking', target='local_speaker', prepare=True, scope=f'office-check:{index}')
            deadline = time.monotonic()+30
            while time.monotonic() < deadline:
                current = dispatcher.get(job['id'])
                if current['status'] in TERMINAL: break
                time.sleep(.05)
            assert current['status'] == 'ready', current
            checks.append({key:current[key] for key in ('status','cache_hit','render_ms','total_ms')})
        assert checks[1]['cache_hit']
        from scripts.voice_transport_check import run as check_transport
        report['voice_transport'] = check_transport()
        report.update(tts_preparation=dict(passed=True, checks=checks, audible_confirmed=False), passed=True)
    except Exception as exc:
        report['error_type'] = type(exc).__name__
    finally:
        if process and process.is_alive(): process.terminate(); process.join(timeout=5)
        if voice: voice.stop()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report
