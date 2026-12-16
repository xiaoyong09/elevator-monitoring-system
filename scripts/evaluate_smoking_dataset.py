"""Run the silent smoking replay over a reviewed local dataset manifest."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.replay_smoking import DEFAULT_MODEL, replay


def aggregate_reports(reports: list[dict]) -> dict:
    totals = defaultdict(lambda: defaultdict(float))
    for report in reports:
        for model, result in report.get('models', {}).items():
            totals[model]['clips'] += 1
            totals[model]['events'] += result.get('event_count', 0)
            metrics = result.get('annotated_metrics')
            if metrics:
                totals[model]['negative_alerts'] += metrics.get('negative_alerts', metrics.get('false_positives', 0))
                for key in ('true_positives', 'false_negatives', 'false_positives',
                            'reviewed_positive_events', 'reviewed_negative_hours'):
                    totals[model][key] += metrics.get(key, 0) or 0
    summary = {}
    for model, values in totals.items():
        tp, fn, fp = (values[key] for key in ('true_positives', 'false_negatives', 'false_positives'))
        negative_hours = values['reviewed_negative_hours']
        summary[model] = {
            'clips': int(values['clips']),
            'events': int(values['events']),
            'reviewed_positive_events': int(values['reviewed_positive_events']),
            'true_positives': int(tp),
            'false_negatives': int(fn),
            'false_positives': int(fp),
            'event_recall': round(tp / (tp + fn), 4) if tp + fn else None,
            'event_precision': round(tp / (tp + fp), 4) if tp + fp else None,
            'reviewed_negative_hours': round(negative_hours, 4),
            'false_alerts_per_negative_hour': round(values['negative_alerts'] / negative_hours, 4) if negative_hours else None,
            'minimum_baseline_sample_gate': bool(tp + fn >= 20 and negative_hours >= 2),
            'warning': None if tp + fn >= 20 and negative_hours >= 2 else
                '样本量不足。至少需要20个已确认正例事件和2小时已审核负例，且仍只代表当前数据集。',
        }
    return summary


def evaluate_manifest(manifest_path, output_dir, smoking_models=None, max_seconds=600):
    manifest_path = Path(manifest_path).resolve()
    output_dir = Path(output_dir).resolve()
    if not manifest_path.is_file():
        raise ValueError('数据清单不存在')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    clips = manifest.get('clips')
    if not isinstance(clips, list) or not clips:
        raise ValueError('数据清单clips必须是非空数组')
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError('输出目录必须不存在或为空，防止覆盖既有评估证据')
    output_dir.mkdir(parents=True, exist_ok=True)
    models = smoking_models or [DEFAULT_MODEL]
    reports = []
    for index, clip in enumerate(clips, 1):
        if not isinstance(clip, dict) or not clip.get('video'):
            raise ValueError(f'clip {index}缺少video')
        clip_id = str(clip.get('clip_id') or f'clip-{index:03d}')
        safe_id = re.sub(r'[^A-Za-z0-9_.-]+', '-', clip_id).strip('-') or f'clip-{index:03d}'
        video = Path(clip['video'])
        if not video.is_absolute():
            video = manifest_path.parent / video
        annotations = clip.get('annotations')
        if annotations:
            annotations = Path(annotations)
            if not annotations.is_absolute():
                annotations = manifest_path.parent / annotations
        report = replay(video, output_dir / f'{safe_id}.jsonl', smoking_model=models,
            max_seconds=float(clip.get('max_seconds', max_seconds)),
            confidence=float(manifest.get('confidence', .65)),
            interval_seconds=float(manifest.get('interval_seconds', 1.0)),
            min_samples=int(manifest.get('min_samples', 3)),
            confirm_seconds=float(manifest.get('confirm_seconds', 2.0)),
            annotations_path=annotations)
        reports.append(report)
    result = {
        'dataset_name': manifest.get('dataset_name'),
        'clip_count': len(reports),
        'models': aggregate_reports(reports),
        'clips': [dict(source=report['source'], models=report['models']) for report in reports],
        'no_speech': True,
        'no_business_alarm': True,
        'interpretation': 'Metrics apply only to confirmed annotations in this dataset and are not automatic field-accuracy claims.',
    }
    summary = output_dir / 'dataset-summary.json'
    summary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result | {'summary': str(summary)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--smoking-model', action='append', dest='smoking_models')
    parser.add_argument('--max-seconds', type=float, default=600)
    args = parser.parse_args()
    try:
        result = evaluate_manifest(args.manifest, args.output_dir,
            smoking_models=args.smoking_models, max_seconds=args.max_seconds)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
