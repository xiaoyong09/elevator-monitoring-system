"""Verify an actual old pilot upgrade in fresh, isolated application/data directories."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from backend.core.doorway_obstruction import DoorwayObstruction
from backend.models.elevator import Elevator, ROIPosition
from backend.services.database import DatabaseService
from scripts.verify_video_pilot_package import verify
from scripts.video_pilot_release import RELEASE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old-app', type=Path, required=True)
    parser.add_argument('--installer', type=Path, required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18705)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=False)
    app, runtime = workspace / 'App', workspace / 'Data'
    shutil.copytree(args.old_app.resolve(), app)
    (app / 'video-pilot-install.json').write_text(json.dumps({
        'app': 'ElevatorMonitorVideoPilot', 'release': '2026.11.26-video-pilot'}), encoding='utf-8')
    (runtime / 'config').mkdir(parents=True)
    settings = json.loads((ROOT / 'config/video-only.json').read_text(encoding='utf-8'))
    token = secrets.token_urlsafe(32)
    settings.update(operator_token=token, ai_vision_person_confirm_threshold=.6,
                    ai_vision_model_path=str(app / '_internal/assets/models/yolov8n.onnx'),
                    db_path=str(runtime / 'data/elevator.db'))
    config = runtime / 'config/system.json'
    config.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    before = config.read_bytes()
    device = Elevator(id='upgrade-synthetic', name='Upgrade synthetic', rois=[
        ROIPosition(10, 20, 8, 40, type='door'), ROIPosition(20, 30, 40, 50, type='doorway')])
    db = DatabaseService(str(runtime / 'data/elevator.db'))
    assert db.save_elevator(device)
    legacy = dict(suspect_threshold=123, door_block_occlusion_diff_threshold=25)
    with db._get_connection(write=True) as conn:
        conn.execute('UPDATE elevators SET config=?, last_calibration=? WHERE id=?',
                     (json.dumps(legacy), json.dumps(dict(config=legacy, previous_config=legacy,
                        door_baseline_reference_config=legacy)), device.id))
    reference = runtime / 'data/doorway-baselines' / (hashlib.sha256(device.id.encode()).hexdigest()[:20] + '.npz')
    DoorwayObstruction(reference).capture_empty([np.full((100, 100, 3), 100, np.uint8)] * 6, device.rois[1])
    reference_before = reference.read_bytes()
    subprocess.run([str(args.installer.resolve()), '--target-dir', str(app), '--no-launch', '--no-shortcut'],
                   check=True, capture_output=True, timeout=90,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    assert json.loads((app / 'video-pilot-install.json').read_text(encoding='utf-8'))['release'] == RELEASE
    report = verify(app / 'ElevatorMonitorVideoPilot.exe', runtime, args.output, args.port)
    after = json.loads(config.read_text(encoding='utf-8'))
    restored = db.get_elevator(device.id)
    checks = dict(old_install_marker_accepted=True,
                  operator_token_preserved=after['operator_token'] == token,
                  custom_person_threshold_preserved=after['ai_vision_person_confirm_threshold'] == .6,
                  device_and_rois_preserved=restored is not None and restored.rois == device.rois,
                  legacy_unknown_config_loaded=restored.config.to_dict()['door_block_occlusion_diff_threshold'] == 25,
                  legacy_calibration_loaded=restored.last_calibration.previous_config.suspect_threshold == 123,
                  empty_reference_file_preserved=reference.read_bytes() == reference_before,
                  prelaunch_config_backup_verified=(runtime / 'backups' / RELEASE / 'system-before-upgrade.json').read_bytes() == before)
    assert all(checks.values()), 'Upgrade preservation failed'
    report['upgrade_checks'] = checks
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': True, 'upgrade_checks': checks}))


if __name__ == '__main__':
    main()
