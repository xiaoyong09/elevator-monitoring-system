"""In-memory service heartbeat; no camera, network or SQLite work on /health."""
import os
import time
import uuid
import threading


def working_set_bytes():
    if os.name != 'nt':
        return None
    import ctypes
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
            'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
    kernel = ctypes.WinDLL('kernel32')
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi = ctypes.WinDLL('psapi')
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return counters.WorkingSetSize
    return None


class RuntimeHealth:
    def __init__(self):
        self.started = time.monotonic()
        self.instance_id = uuid.uuid4().hex
        self.last_beat = self.started
        self.loop_lag_ms = 0.0
        self.max_loop_lag_ms = 0.0

    def beat(self, expected):
        self.last_beat = time.monotonic()
        self.loop_lag_ms = round(max(0, self.last_beat - expected) * 1000, 2)
        self.max_loop_lag_ms = max(self.max_loop_lag_ms, self.loop_lag_ms)

    def snapshot(self):
        return dict(pid=os.getpid(), instance_id=self.instance_id, uptime_seconds=round(time.monotonic()-self.started, 2),
                    thread_count=threading.active_count(), working_set_bytes=working_set_bytes(),
                    process_cpu_seconds=round(os.times().user + os.times().system, 3),
                    event_loop_lag_ms=self.loop_lag_ms, max_event_loop_lag_ms=self.max_loop_lag_ms)
