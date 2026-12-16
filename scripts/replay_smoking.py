"""Offline, silent smoking-model evaluation. No speech or business alarms."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import argparse
import hashlib
import json
import math
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2
from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.core.smoking_detector import DEFAULT_MODEL, SmokingConsensus, SmokingModel, SmokingSettings


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _percentiles(values: list[float]) -> dict:
    if not values:
        return {'count': 0, 'p50_ms': None, 'p95_ms': None, 'max_ms': None}
    ordered = sorted(values)
    return {
        'count': len(ordered),
        'p50_ms': round(statistics.median(ordered), 2),
        'p95_ms': round(ordered[min(len(ordered) - 1, math.ceil(.95 * len(ordered)) - 1)], 2),
        'max_ms': round(max(ordered), 2),
    }


def evaluate_annotations(events: list[dict], annotation: dict | None, duration: float) -> dict | None:
    """Event-level metrics over explicitly reviewed intervals only."""
    if annotation is None:
        return None
    segments = annotation.get('segments')
    if not isinstance(segments, list):
        raise ValueError('annotations must contain a segments list')

    reviewed = []
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise ValueError(f'annotation segment {index} must be an object')
        start, end = float(segment['start_seconds']), float(segment['end_seconds'])
        label = str(segment.get('label', '')).strip().lower()
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration + 0.05):
            raise ValueError(f'annotation segment {index} has invalid time bounds')
        if label not in {'smoking', 'non_smoking'}:
            raise ValueError(f'annotation segment {index} label must be smoking or non_smoking')
        if segment.get('review_status') != 'confirmed':
            continue
        reviewed.append({**segment, 'start_seconds': start, 'end_seconds': min(end, duration), 'label': label})
    reviewed.sort(key=lambda item: (item['start_seconds'], item['end_seconds']))
    for previous, current in zip(reviewed, reviewed[1:]):
        if current['start_seconds'] < previous['end_seconds']:
            raise ValueError('confirmed annotation segments must not overlap')

    matched_segments: set[int] = set()
    false_positive_segments: set[int] = set()
    false_positive_events: set[int] = set()
    negative_alerts = 0
    unlabeled_events = 0
    for event_index, event in enumerate(sorted(events, key=lambda item: item['seconds'])):
        at = float(event['seconds'])
        nearest = next((i for i, segment in enumerate(reviewed)
                        if segment['start_seconds'] <= at < segment['end_seconds']), None)
        if nearest is None:
            unlabeled_events += 1
            continue
        segment = reviewed[nearest]
        if segment['label'] == 'smoking' and nearest not in matched_segments:
            matched_segments.add(nearest)
        else:
            false_positive_events.add(event_index)
            if segment['label'] == 'non_smoking':
                false_positive_segments.add(nearest)
                negative_alerts += 1

    positive_count = sum(segment['label'] == 'smoking' for segment in reviewed)
    negative_seconds = sum(segment['end_seconds'] - segment['start_seconds']
                           for segment in reviewed if segment['label'] == 'non_smoking')
    tp = len(matched_segments)
    fn = positive_count - tp
    fp = len(false_positive_events)
    tn = max(0, sum(segment['label'] == 'non_smoking' for segment in reviewed) - len(false_positive_segments))
    return {
        'annotation_clip_id': annotation.get('clip_id'),
        'review_status': 'confirmed' if reviewed else 'no_confirmed_segments',
        'reviewed_positive_events': positive_count,
        'reviewed_negative_segments': sum(segment['label'] == 'non_smoking' for segment in reviewed),
        'true_positives': tp,
        'false_negatives': fn,
        'false_positives': fp,
        'true_negative_segments': tn,
        'event_recall': round(tp / positive_count, 4) if positive_count else None,
        'event_precision': round(tp / (tp + fp), 4) if tp + fp else None,
        'negative_alerts': negative_alerts,
        'false_alerts_per_negative_hour': round(negative_alerts * 3600 / negative_seconds, 4) if negative_seconds else None,
        'reviewed_negative_hours': negative_seconds / 3600,
        'unmatched_prediction_events': fp,
        'unlabeled_prediction_events': unlabeled_events,
        'metrics_warning': None if positive_count and negative_seconds else
            'Need confirmed positive events and reviewed negative duration before quoting field metrics',
    }


def _quality(width: int, height: int) -> dict:
    if width < 640 or height < 360:
        return {'status': 'unsupported', 'reason': 'source_resolution_insufficient',
                'message': '输入低于640x360，吸烟识别不运行。优先验证摄像机高清主码流。'}
    if width * height > 1920 * 1080:
        return {'status': 'unsupported', 'reason': 'source_resolution_exceeds_budget',
                'message': '输入高于1080P预算。请使用稳定、清晰且处于预算内的主码流。'}
    return {'status': 'supported_for_experiment', 'reason': None,
            'message': '分辨率符合实验输入门槛，不代表识别效果已达标。'}


def replay(video, output, person_model=None, smoking_model=None, max_seconds=600,
           confidence=.65, interval_seconds=1.0, min_samples=3, confirm_seconds=2.0,
           annotations_path=None):
    video, output = Path(video).resolve(), Path(output).resolve()
    if not 1 <= float(max_seconds) <= 3600:
        raise ValueError('max_seconds must be 1..3600')
    if not video.is_file():
        raise ValueError('请提供本地录像文件')
    if output.exists():
        raise FileExistsError(output)
    summary_path = output.with_suffix(output.suffix + '.summary.json')
    if summary_path.exists():
        raise FileExistsError(summary_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    person_model = Path(person_model or ROOT / 'assets/models/yolov8n.onnx').resolve()
    model_paths = smoking_model if isinstance(smoking_model, (list, tuple)) else [smoking_model]
    model_paths = [Path(path or DEFAULT_MODEL).resolve() for path in model_paths]
    if not model_paths or len(set(model_paths)) != len(model_paths):
        raise ValueError('至少提供一个模型，且不能重复')
    for path in [person_model, *model_paths]:
        if not path.is_file():
            raise ValueError(f'模型文件不存在：{path.name}')
    if annotations_path:
        annotation = json.loads(Path(annotations_path).read_text(encoding='utf-8'))
        expected_source = str(annotation.get('source_sha256') or '').strip().lower()
        actual_source = file_sha256(video)
        if expected_source and expected_source != actual_source:
            raise ValueError('标注文件source_sha256与录像不一致，已停止评估')
    else:
        annotation = None

    settings = SmokingSettings(mode='observe', confidence=confidence,
        interval_seconds=interval_seconds, min_samples=min_samples, confirm_seconds=confirm_seconds)
    cv2.setNumThreads(1)
    person = AIVisionDetector(AIVisionConfig(enabled=True, model_path=str(person_model), input_size=640))
    smoking_models, consensus, model_metadata = {}, {}, []
    try:
        for path in model_paths:
            digest = file_sha256(path)
            key = f'{path.stem}-{digest[:8]}'
            if key in smoking_models:
                raise ValueError('候选模型内容重复，无需在同一次评估中重复运行')
            smoking_models[key] = SmokingModel(path)
            consensus[key] = SmokingConsensus()
            model_metadata.append(dict(name=key, file=path.name, sha256=digest))

        cap = cv2.VideoCapture(str(video))
        if not cap.isOpened():
            cap.release()
            raise ValueError('录像无法打开或解码')
        fps = float(cap.get(cv2.CAP_PROP_FPS))
        reported_frames = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT)))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fourcc_value = int(cap.get(cv2.CAP_PROP_FOURCC))
        fourcc = ''.join(chr((fourcc_value >> (8 * shift)) & 0xff) for shift in range(4)).strip('\x00 ')
        quality = _quality(width, height)
        if not math.isfinite(fps) or fps <= 0:
            cap.release()
            raise ValueError('录像帧率无效')

        sampled = person_frames = decoded = 0
        skip_reasons = Counter()
        person_inference_ms, smoking_inference_ms = [], {key: [] for key in smoking_models}
        events = {key: [] for key in smoking_models}
        index = 0
        next_sample = 0.0
        started = time.perf_counter()
        try:
            with output.open('x', encoding='utf-8') as stream:
                manifest = dict(kind='manifest', simulated=False, offline=True,
                    source_name=video.name, source_sha256=file_sha256(video),
                    source_clock='decoded_frame_index_div_fps', fps=fps,
                    reported_frame_count=reported_frames, reported_duration_seconds=round(reported_frames / fps, 3) if reported_frames else None,
                    width=width, height=height, fourcc=fourcc, quality=quality,
                    person_model_name=person_model.name, person_model_sha256=file_sha256(person_model),
                    smoking_models=model_metadata,
                    confidence=confidence, interval_seconds=interval_seconds,
                    min_samples=min_samples, confirm_seconds=confirm_seconds,
                    no_speech=True, no_business_alarm=True, field_accuracy_verified=False,
                    annotations_attached=annotation is not None)
                stream.write(json.dumps(manifest, ensure_ascii=False) + '\n')

                while index / fps <= max_seconds:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    seconds = index / fps
                    index += 1
                    decoded += 1
                    if seconds + 1e-9 < next_sample:
                        continue
                    next_sample = seconds + interval_seconds
                    sampled += 1
                    if quality['status'] == 'unsupported':
                        skip_reasons[quality['reason']] += 1
                        for current in consensus.values():
                            current.reset()
                        stream.write(json.dumps(dict(kind='sample', frame=index, seconds=round(seconds, 3),
                            skip_reason=quality['reason'], width=width, height=height), ensure_ascii=False) + '\n')
                        continue

                    inference_started = time.perf_counter()
                    raw_people = person._apply_lightweight_tracking(person._infer(frame), now=seconds + 1)
                    person_inference_ms.append((time.perf_counter() - inference_started) * 1000)
                    people = [item for item in raw_people if item.get('label') == 'person'
                        and item.get('track_confirmed') and item.get('confidence', 0) >= .55
                        and item['box']['height'] >= 120 and item['box']['width'] >= 40]
                    person_frames += bool(people)

                    model_results = {}
                    for key, model in smoking_models.items():
                        inference_started = time.perf_counter()
                        candidates = model.detect(frame, people[:3], confidence) if people else []
                        if people:
                            smoking_inference_ms[key].append((time.perf_counter() - inference_started) * 1000)
                        event = consensus[key].observe(seconds + 1, candidates, settings, now=seconds)
                        if event:
                            event_record = dict(seconds=round(seconds, 3), frame=index,
                                observation_count=event['observation_count'], track_id=event['track_id'],
                                confidence=max((item['confidence'] for item in event['candidate_detections']), default=None),
                                decision_basis=event['decision_basis'])
                            events[key].append(event_record)
                            image = output.with_name(f'{output.stem}-{key}-event-{len(events[key])}.jpg')
                            encoded_ok, encoded = cv2.imencode('.jpg', frame)
                            if encoded_ok:
                                with image.open('xb') as snapshot:
                                    snapshot.write(encoded.tobytes())
                                event_record['image'] = image.name
                        model_results[key] = dict(candidates=candidates, event=event)

                    stream.write(json.dumps(dict(kind='sample', frame=index, seconds=round(seconds, 3),
                        people=[dict(track_id=item.get('track_id'), confidence=item.get('confidence'), box=item['box'])
                                for item in people[:3]], model_results=model_results,
                        offline=True, voice_sent=False), ensure_ascii=False) + '\n')
            if decoded == 0:
                raise ValueError('录像没有可解码视频帧')
        finally:
            cap.release()

        measured_duration = decoded / fps
        result = dict(
            source=dict(name=video.name, sha256=file_sha256(video), width=width, height=height,
                fps=round(fps, 4), fourcc=fourcc, reported_frame_count=reported_frames,
                decoded_frames=decoded, duration_seconds=round(measured_duration, 3), quality=quality),
            sampling=dict(samples=sampled, interval_seconds=interval_seconds,
                person_frames_with_confirmed_tracks=person_frames,
                person_detector=_percentiles(person_inference_ms),
                smoking_models={key: _percentiles(values) for key, values in smoking_inference_ms.items()},
                skip_reasons=dict(skip_reasons)),
            models={key: dict(event_count=len(value), events=value,
                annotated_metrics=evaluate_annotations(value, annotation, measured_duration)
                if person_inference_ms else None)
                for key, value in events.items()},
            wall_time_seconds=round(time.perf_counter() - started, 3),
            interpretation='Resolution support is an input gate only. Unannotated detections do not establish recall, precision, or field accuracy.',
        )
        result['accuracy_not_measured'] = not any(
            (entry['annotated_metrics'] or {}).get('review_status') == 'confirmed'
            for entry in result['models'].values())
        with summary_path.open('x', encoding='utf-8') as summary:
            json.dump(result, summary, ensure_ascii=False, indent=2)
        return result | {'output': str(output), 'summary': str(summary_path)}
    finally:
        person.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', required=True, help='本地mp4/avi/mov等录像')
    parser.add_argument('--output', required=True, help='新建JSONL路径，已存在文件不覆盖')
    parser.add_argument('--person-model')
    parser.add_argument('--smoking-model', action='append', dest='smoking_models',
        help='可重复传入，用于同录像同人体结果的模型对比')
    parser.add_argument('--annotations', help='人工审核区间JSON，格式见docs/smoking-phase1-development.md')
    parser.add_argument('--max-seconds', type=float, default=600)
    parser.add_argument('--confidence', type=float, default=.65)
    parser.add_argument('--interval-seconds', type=float, default=1.0)
    parser.add_argument('--min-samples', type=int, default=3)
    parser.add_argument('--confirm-seconds', type=float, default=2.0)
    args = parser.parse_args()
    if not 1 <= args.max_seconds <= 3600:
        parser.error('--max-seconds must be 1..3600')
    try:
        result = replay(args.video, args.output, person_model=args.person_model,
            smoking_model=args.smoking_models or [DEFAULT_MODEL], max_seconds=args.max_seconds,
            confidence=args.confidence, interval_seconds=args.interval_seconds,
            min_samples=args.min_samples, confirm_seconds=args.confirm_seconds,
            annotations_path=args.annotations)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
