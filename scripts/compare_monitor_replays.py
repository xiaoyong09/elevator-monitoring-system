"""Compare paired replay_video_only reports. No video, images or identities are exported."""
import argparse
import json
from pathlib import Path


def compare(before, after):
    for key in ('video', 'roi_config', 'sample_seconds', 'sample_count'):
        if not before.get(key) or before[key] != after.get(key):
            raise ValueError(f'incompatible replay inputs: {key}')
    if after.get('fallback'):
        raise ValueError('candidate runtime fell back')
    for report in (before, after):
        if len(report['observations']) != report['sample_count']:
            raise ValueError('incomplete replay')
    result = dict(samples=before['sample_count'], runtime=after.get('runtime'),
                  alarm_match=before['alarms'] == after['alarms'], changed_samples=0,
                  confidence_samples=0, max_confidence_delta=0., first_changes=[])

    def differences(a, b, path):
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys()):
                if key in ('submitted_at', 'updated_at', 'timestamp', 'inference_ms', 'at', 'created_at'):
                    continue
                if key not in a or key not in b:
                    yield path + '.' + key, None
                else:
                    yield from differences(a[key], b[key], path + '.' + key)
        elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for i, (x, y) in enumerate(zip(a, b)):
                yield from differences(x, y, f'{path}[{i}]')
        elif (path.startswith('.occupancy.') and path.endswith('.confidence')
              and isinstance(a, (float, int)) and isinstance(b, (float, int))):
            yield path, abs(a-b)
        else:
            yield path, None

    for left, right in zip(before['observations'], after['observations']):
        if left['video_seconds'] != right['video_seconds']:
            raise ValueError('different sample clocks')
        changes = list(differences(left, right, ''))
        deltas = [delta for _, delta in changes if delta is not None]
        if deltas:
            result['confidence_samples'] += 1
            result['max_confidence_delta'] = max(result['max_confidence_delta'], max(deltas))
        fields = [path for path, delta in changes if delta is None]
        if fields:
            result['changed_samples'] += 1
            if len(result['first_changes']) < 5:
                result['first_changes'].append(dict(seconds=left['video_seconds'], fields=fields))
    result['max_confidence_delta'] = round(result['max_confidence_delta'], 6)
    result['passed'] = (result['alarm_match'] and not result['changed_samples']
                        and result['max_confidence_delta'] <= .0001)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    names = {p.name for p in args.baseline.glob('*.json')}
    if not names or names != {p.name for p in args.candidate.glob('*.json')}:
        parser.error('provide two directories with matching non-empty sets of replay reports')
    reports = {name: compare(*(json.loads((folder / name).read_text(encoding='utf-8'))
                               for folder in (args.baseline, args.candidate))) for name in sorted(names)}
    print(json.dumps(reports, indent=2))
    sys_exit = 0 if all(item['passed'] for item in reports.values()) else 1
    raise SystemExit(sys_exit)
