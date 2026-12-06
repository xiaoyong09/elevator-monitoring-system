"""Terminate only this test's owned worker and verify bounded automatic recovery."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.video_pilot_release import RELEASE
from scripts.pilot_websocket_check import check_websockets


def verify(command, runtime, output, port):
    runtime, output = runtime.resolve(), output.resolve()
    (runtime / 'config').mkdir(parents=True, exist_ok=True)
    if not (runtime / 'config/system.json').exists():
        (runtime / 'config/system.json').write_bytes((ROOT / 'config/video-only.json').read_bytes())
    opener = build_opener(ProxyHandler({}))
    base = f'http://127.0.0.1:{port}'
    def health():
        try:
            with opener.open(base + '/health', timeout=1) as response:
                return json.load(response)
        except Exception:
            return None
    assert health() is None, 'Test port already in use'
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.with_suffix('.log').open('wb') as log:
        process = subprocess.Popen(command + ['--runtime-dir', str(runtime), '--port', str(port), '--no-browser'],
            cwd=ROOT, stdout=log, stderr=log, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        def wait_ready(old_pid=None):
            deadline = time.monotonic() + 70
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f'Parent exited {process.returncode}; see {output.with_suffix(".log")}')
                result = health()
                if result and result.get('release') == RELEASE and result.get('pid') != old_pid:
                    return result
                time.sleep(.5)
            raise TimeoutError('Owned worker did not become healthy')
        try:
            first = wait_ready()
            time.sleep(6)  # Allow first supervisor health/resume snapshot.
            duplicate = subprocess.run(command + ['--runtime-dir', str(runtime), '--port', str(port), '--no-browser'],
                cwd=ROOT, capture_output=True, timeout=20, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            assert duplicate.returncode == 2, 'Duplicate runtime owner was not refused'
            events_path = runtime / 'logs/video-only/service-events.jsonl'
            events = [json.loads(line) for line in events_path.read_text(encoding='utf-8').splitlines()]
            started = [e for e in events if e['event'] == 'worker_started']
            assert started[-1]['pid'] == first['pid'] and first['pid'] != process.pid
            # Authorization is narrowly scoped to the child spawned for this
            # test, whose PID is corroborated by both /health and parent events.
            os.kill(first['pid'], signal.SIGTERM)
            after = wait_ready(old_pid=first['pid'])
            check_websockets(base)
            assert after['instance_id'] != first['instance_id']
            events = [json.loads(line) for line in events_path.read_text(encoding='utf-8').splitlines()]
            assert any(e['event'] == 'recovery_restart' for e in events)
            report = dict(passed=True, release=RELEASE, scope='local_owned_worker_exit_recovery_not_field_root_cause',
                          new_worker_pid_verified=True, instance_changed=True, real_websocket_after_restart=True,
                          restart_event_recorded=True)
            report['app_sha256'] = hashlib.sha256(Path(command[0]).read_bytes()).hexdigest()
            report['duplicate_runtime_owner_refused'] = True
        finally:
            process.terminate()
            process.wait(timeout=15)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and health() is not None:
            time.sleep(.25)
        assert health() is None, 'Worker was orphaned after parent termination'
        report['no_orphan_worker_after_parent_termination'] = True
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path)
    parser.add_argument('--runtime', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18703)
    args = parser.parse_args()
    code = f"import sys,runpy;sys.path[:0]={sys.path!r};runpy.run_path({str(ROOT / 'scripts/video_pilot_launcher.py')!r},run_name='__main__')"
    command = [str(args.app.resolve())] if args.app else [getattr(sys, '_base_executable', sys.executable), '-c', code]
    verify(command, args.runtime, args.output, args.port)
