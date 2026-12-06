"""Own one service process, check real health, and bound automatic recovery."""
from __future__ import annotations
from collections import deque
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.request import ProxyHandler, Request, build_opener


def own_worker_job(worker):
    """Windows kernel closes the child even if the parent is forcibly terminated."""
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes
    class Basic(ctypes.Structure):
        _fields_ = [('ProcessTime', ctypes.c_int64), ('JobTime', ctypes.c_int64), ('Flags', wintypes.DWORD),
                    ('MinWorkingSet', ctypes.c_size_t), ('MaxWorkingSet', ctypes.c_size_t),
                    ('ActiveProcessLimit', wintypes.DWORD), ('Affinity', ctypes.c_size_t),
                    ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]
    class IO(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in ('ReadOps', 'WriteOps', 'OtherOps', 'ReadBytes', 'WriteBytes', 'OtherBytes')]
    class Extended(ctypes.Structure):
        _fields_ = [('Basic', Basic), ('IO', IO), ('ProcessMemory', ctypes.c_size_t), ('JobMemory', ctypes.c_size_t),
                    ('PeakProcessMemory', ctypes.c_size_t), ('PeakJobMemory', ctypes.c_size_t)]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    info = Extended()
    info.Basic.Flags = 0x2000
    if not job or not kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) or not kernel.AssignProcessToJobObject(job, int(worker._handle)):
        if job:
            kernel.CloseHandle(job)
        raise OSError(ctypes.get_last_error(), 'Could not establish owned worker lifetime')
    return lambda: kernel.CloseHandle(job)


class RecoveryPolicy:
    def __init__(self, startup_grace=60, failure_limit=3, max_restarts=3, window=600):
        self.startup_grace, self.failure_limit = startup_grace, failure_limit
        self.max_restarts, self.window = max_restarts, window
        self.failures = 0
        self.started = 0
        self.restarts = deque()

    def launched(self, now):
        self.started, self.failures = now, 0

    def observe(self, now, *, alive, healthy):
        if healthy:
            self.failures = 0
            return 'keep'
        if alive and now - self.started < self.startup_grace:
            return 'keep'
        self.failures += 1
        if alive and self.failures < self.failure_limit:
            return 'keep'
        while self.restarts and now - self.restarts[0] > self.window:
            self.restarts.popleft()
        if len(self.restarts) >= self.max_restarts:
            return 'stop'
        self.restarts.append(now)
        return 'restart'


def append_event(runtime, **payload):
    root = runtime / 'logs/video-only'
    root.mkdir(parents=True, exist_ok=True)
    path = root / 'service-events.jsonl'
    if path.exists() and path.stat().st_size > 2 * 1024 * 1024:
        path.replace(path.with_suffix('.previous.jsonl'))
    with path.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps({'at': datetime.now().isoformat(timespec='seconds'), **payload}) + '\n')


def read_health(url, *, expected_release, expected_pid):
    with build_opener(ProxyHandler({})).open(url + '/health', timeout=2) as response:
        data = json.load(response)
    if data.get('status') == 'healthy' and data.get('release') == expected_release and data.get('pid') == expected_pid:
        return data
    return None


def run_supervised(command, runtime: Path, port: int, release: str, *, no_browser=False,
                   startup_grace=60, failure_limit=3, interval=5, max_restarts=3):
    # A per-runtime OS lock prevents two programs opening the same SQLite and
    # camera feeds. No system-wide process search/kill is used.
    runtime.mkdir(parents=True, exist_ok=True)
    lock = (runtime / 'service.lock').open('a+b')
    if os.fstat(lock.fileno()).st_size == 0:
        lock.write(b'1'); lock.flush()
    lock.seek(0)
    try:
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        print('[FAIL] Another pilot instance already owns this runtime. Close it before starting again.', flush=True)
        return 2
    policy = RecoveryPolicy(startup_grace=startup_grace, failure_limit=failure_limit, max_restarts=max_restarts)
    worker, log, close_job = None, None, None
    url = f'http://127.0.0.1:{port}'
    resume_ids, first_launch, opened = [], True, False
    opener = build_opener(ProxyHandler({}))
    try:
        while True:
            if worker is None:
                log_path = runtime / 'logs/video-only/service-console.log'
                log_path.parent.mkdir(parents=True, exist_ok=True)
                if log_path.exists() and log_path.stat().st_size > 4 * 1024 * 1024:
                    log_path.replace(log_path.with_suffix('.previous.log'))
                log = log_path.open('ab')
                env = dict(os.environ)
                # Device IDs are read from this owned worker's authenticated
                # endpoint, kept only for an automatic restart in this session.
                env['VIDEO_PILOT_RESUME_IDS'] = json.dumps(resume_ids if not first_launch else [])
                worker = subprocess.Popen(command, cwd=runtime, env=env, stdout=log, stderr=log,
                                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                close_job = own_worker_job(worker)
                policy.launched(time.monotonic())
                append_event(runtime, event='worker_started', pid=worker.pid, restart=not first_launch)
                first_launch = False
                print(f'[INFO] Service PID {worker.pid}; startup/model checks running. Logs: {log_path}', flush=True)
            start = time.perf_counter()
            sample = None
            try:
                sample = read_health(url, expected_release=release, expected_pid=worker.pid)
                healthy = bool(sample)
            except Exception:
                healthy = False
            if healthy:
                try:
                    config = json.loads((runtime / 'config/system.json').read_text(encoding='utf-8'))
                    request = Request(url + '/api/system/recovery-state', headers={'X-Operator-Token': config['operator_token']})
                    with opener.open(request, timeout=2) as response:
                        state = json.load(response)
                    if state.get('resume_complete'):
                        resume_ids = state.get('running_monitor_ids', [])
                except Exception:
                    pass
            append_event(runtime, event='health_sample', pid=worker.pid, healthy=healthy,
                         alive=worker.poll() is None, probe_ms=round((time.perf_counter()-start)*1000, 2),
                         metrics={k: sample[k] for k in ('thread_count', 'working_set_bytes', 'process_cpu_seconds', 'event_loop_lag_ms', 'max_event_loop_lag_ms')
                                  if sample and isinstance(sample.get(k), (int, float))},
                         database=sample.get('database_diagnostics', {}) if sample else {})
            action = policy.observe(time.monotonic(), alive=worker.poll() is None, healthy=healthy)
            if healthy and not opened:
                print(f'[OK] FIELD PILOT {release}: {url}', flush=True)
                if not no_browser:
                    import webbrowser
                    webbrowser.open(url)
                opened = True
            if action in {'restart', 'stop'}:
                append_event(runtime, event='recovery_' + action, pid=worker.pid, exit_code=worker.poll(),
                             consecutive_failures=policy.failures)
                if worker.poll() is None:
                    worker.terminate()
                    worker.wait(timeout=10)
                log.close()
                if close_job:
                    close_job()
                    close_job = None
                worker, log = None, None
                if action == 'stop':
                    print('[FAIL] Three automatic recoveries within 10 minutes. Stopped; export diagnostics and inspect before restarting.', flush=True)
                    return 1
                print('[WARN] Service unhealthy; restarting the owned worker. Alarm evidence must be confirmed again.', flush=True)
                time.sleep(min(10, len(policy.restarts) * 2))
                continue
            time.sleep(interval)
    except KeyboardInterrupt:
        append_event(runtime, event='operator_stopped')
        return 0
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            worker.wait(timeout=10)
        if log:
            log.close()
        if close_job:
            close_job()
        lock.close()
