"""Isolated door sequences: no API, cameras, database, notifications or live monitor."""
from __future__ import annotations
import json
from pathlib import Path
from backend.core.doorway_obstruction import FailedClosureEvidence
from scripts.video_pilot_release import RELEASE


def run(output: Path) -> dict:
    sequences = {
        'failed_closure_positive': [('open', 8), ('closing', 2), ('opening', 2)] * 7,
        'normal_complete_cycles': [('open', 8), ('closing', 2), ('closed', 4), ('opening', 2)] * 7,
        'normal_open_dwell': [('open', 90)],
        'single_rebound': [('open', 5), ('closing', 2), ('opening', 2), ('open', 90)],
        'single_frame_glints': [('open', 9), ('closing', .1), ('opening', .1)] * 10,
        'passing_traffic': [('open', 8), ('closing', 2), ('opening', 2)] * 7,
        'invalid_video': [('open', 8), ('closing', 2), ('opening', 2)] * 7,
    }
    results = []
    for name, sequence in sequences.items():
        tracker = FailedClosureEvidence()
        elapsed, timeline, alerts = 0., [], []
        for state, seconds in sequence:
            remaining = seconds
            while remaining > 1e-6:
                delta = min(.5, remaining)
                remaining -= delta; elapsed += delta
                value = tracker.update(state, valid=name != 'invalid_video',
                                       traffic=name == 'passing_traffic', delta=delta, threshold=60)
                timeline.append(dict(seconds=round(elapsed, 2), door=state, **value))
                if value['alert']: alerts.append(round(elapsed, 2))
        expected = name == 'failed_closure_positive'
        passed = bool(alerts) == expected and all(not row['object_identified'] for row in timeline)
        results.append(dict(scenario=name, expected_alert=expected, passed=passed, alert_seconds=alerts, timeline=timeline))
    report = dict(release=RELEASE, passed=all(row['passed'] for row in results),
                  scope='isolated_logic_scenarios_not_camera_or_fruit_pit_accuracy', live_alarm_created=False, results=results)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return report
