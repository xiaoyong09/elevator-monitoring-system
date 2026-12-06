"""Offline local-video evaluation. Never sends speech or creates business alarms."""
from pathlib import Path
import argparse
import hashlib
import json
import math
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
import cv2
from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.core.smoking_detector import DEFAULT_MODEL, SmokingModel, SmokingSettings, SmokingConsensus


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def replay(video, output, person_model=None, smoking_model=None, max_seconds=600):
    video, output = Path(video).resolve(), Path(output).resolve()
    if not video.is_file(): raise ValueError('请提供本地录像文件')
    output.parent.mkdir(parents=True, exist_ok=True)
    person_model = Path(person_model or ROOT/'assets/models/yolov8n.onnx').resolve()
    smoking_model = Path(smoking_model or DEFAULT_MODEL).resolve()
    settings = SmokingSettings(mode='observe')
    cv2.setNumThreads(1)
    person = AIVisionDetector(AIVisionConfig(enabled=True, model_path=str(person_model), input_size=640))
    smoking = SmokingModel(smoking_model)
    consensus = SmokingConsensus()
    cap = cv2.VideoCapture(str(video))
    fps = float(cap.get(cv2.CAP_PROP_FPS))
    if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
        cap.release(); raise ValueError('录像不可解码或帧率无效')
    sampled = events = index = 0
    next_sample = 0
    try:
        with output.open('x', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(kind='manifest', simulated=False, offline=True,
                source_sha256=file_sha256(video), source_clock='frame_index_div_fps',
                person_model_sha256=file_sha256(person_model),
                smoking_model_sha256=file_sha256(smoking_model),
                no_speech=True, no_business_alarm=True, field_accuracy_verified=False), ensure_ascii=False)+'\n')
            while index/fps <= max_seconds:
                ok, frame = cap.read()
                if not ok: break
                seconds = index/fps; index += 1
                if seconds < next_sample: continue
                next_sample = seconds+settings.interval_seconds; sampled += 1
                if frame.shape[1] < 640 or frame.shape[0] < 360 or frame.shape[1]*frame.shape[0] > 1920*1080:
                    stream.write(json.dumps(dict(frame=index, seconds=seconds, reason='source_resolution_outside_640x360_to_1080p_budget'))+'\n')
                    consensus.reset(); continue
                detections = person._apply_lightweight_tracking(person._infer(frame), now=seconds+1)
                people = [d for d in detections if d['label']=='person' and d.get('track_confirmed')
                    and d['confidence'] >= .55 and d['box']['height'] >= 120 and d['box']['width'] >= 40]
                candidates = smoking.detect(frame, people, settings.confidence) if people else []
                event = consensus.observe(seconds+1, candidates, settings, now=seconds)
                record = dict(frame=index, seconds=round(seconds, 3), people=people[:3],
                    candidates=candidates, event=event, offline=True, voice_sent=False)
                if event:
                    events += 1
                    image = output.with_name(output.stem+f'-event-{events}.jpg')
                    if image.exists(): raise FileExistsError(image)
                    encoded_ok, encoded = cv2.imencode('.jpg', frame)
                    if encoded_ok: image.write_bytes(encoded.tobytes()); record['image']=image.name
                stream.write(json.dumps(record, ensure_ascii=False)+'\n')
        return dict(samples=sampled, events=events, output=str(output), accuracy_not_measured=True)
    finally:
        cap.release(); person.close()


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', required=True)
    parser.add_argument('--output', required=True, help='New JSONL output; existing files are never overwritten')
    parser.add_argument('--person-model')
    parser.add_argument('--smoking-model')
    parser.add_argument('--max-seconds', type=float, default=600)
    args=parser.parse_args()
    if not 1 <= args.max_seconds <= 3600: parser.error('--max-seconds must be 1..3600')
    print(json.dumps(replay(args.video,args.output,args.person_model,args.smoking_model,args.max_seconds),ensure_ascii=False))
