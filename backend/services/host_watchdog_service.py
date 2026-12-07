"""Phase 2: Host resource telemetry & external dead-man-switch watchdog heartbeat service."""

from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass
from datetime import datetime
import importlib
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile
import threading
import time
from typing import Any, Callable

import httpx

from ..utils.secret_vault import SecretVault, is_encrypted_value


@dataclass
class WatchdogConfig:
    enabled: bool = False
    site_id: str = ""
    heartbeat_url: str = ""
    interval_seconds: int = 120
    secret_token: str = ""

    def normalized(self) -> "WatchdogConfig":
        try:
            interval = int(self.interval_seconds)
        except (TypeError, ValueError):
            interval = 120
        return WatchdogConfig(
            enabled=bool(self.enabled),
            site_id=str(self.site_id or "").strip(),
            heartbeat_url=str(self.heartbeat_url or "").strip(),
            interval_seconds=max(15, min(3600, interval)),
            secret_token=str(self.secret_token or "").strip(),
        )


def _memory_telemetry() -> dict[str, Any]:
    # Prefer psutil if installed; fallback cleanly to Win32 GlobalMemoryStatusEx / /proc/meminfo
    try:
        psutil = importlib.import_module("psutil")
        vm = psutil.virtual_memory()
        return {
            "total_bytes": int(vm.total),
            "used_bytes": int(vm.used),
            "percent": round(float(vm.percent), 1),
        }
    except Exception:
        pass

    if os.name == "nt":
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = _MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            total = int(mem.ullTotalPhys)
            avail = int(mem.ullAvailPhys)
            return {
                "total_bytes": total,
                "used_bytes": max(0, total - avail),
                "percent": round(float(mem.dwMemoryLoad), 1),
            }

    return {"total_bytes": 0, "used_bytes": 0, "percent": 0.0}


class HostWatchdogService:
    """Collects host health telemetry and pushes periodic heartbeats to an external monitor."""

    def __init__(self, runtime_root: Path | str, *, vault: SecretVault | None = None):
        self.runtime_root = Path(runtime_root)
        self.vault = vault or SecretVault(self.runtime_root)
        self.config_path = self.runtime_root / "data" / "watchdog_config.json"
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._last_sent_ts: float | None = None
        self._last_result: dict[str, Any] | None = None

    def _write_json_atomic(self, payload: dict[str, Any]) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.config_path.parent,
            prefix=".watchdog-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            tmp_name = fh.name
        os.replace(tmp_name, self.config_path)

    def _read_config_locked(self) -> WatchdogConfig:
        if not self.config_path.is_file():
            return WatchdogConfig()
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return WatchdogConfig()
        allowed = {k: raw[k] for k in WatchdogConfig().__dict__.keys() if k in (raw or {})}
        cfg = WatchdogConfig(**allowed).normalized()
        if cfg.secret_token and is_encrypted_value(cfg.secret_token):
            try:
                cfg.secret_token = self.vault.decrypt(cfg.secret_token)
            except (ValueError, UnicodeDecodeError):
                cfg.secret_token = ""
        return cfg

    def get_config(self) -> WatchdogConfig:
        with self._lock:
            return self._read_config_locked()

    def update_config(self, updates: dict[str, Any]) -> WatchdogConfig:
        with self._lock:
            current = asdict(self._read_config_locked())
            for key in WatchdogConfig().__dict__.keys():
                if key not in updates or updates[key] is None:
                    continue
                if key == "secret_token":
                    raw_val = str(updates[key] or "").strip()
                    if not raw_val or "***" in raw_val or set(raw_val) == {"*"}:
                        continue
                    current[key] = raw_val
                else:
                    current[key] = updates[key]
            cfg = WatchdogConfig(**current).normalized()
            stored = asdict(cfg)
            if stored["secret_token"]:
                stored["secret_token"] = self.vault.encrypt(stored["secret_token"])
            self._write_json_atomic(stored)
            return cfg

    def collect_telemetry(self, *, active_monitors: int = 0) -> dict[str, Any]:
        target = self.runtime_root / "data" if (self.runtime_root / "data").exists() else self.runtime_root
        disk = shutil.disk_usage(target)
        return {
            "hostname": platform.node(),
            "platform": f"{platform.system()} {platform.release()}",
            "cpu_count": os.cpu_count() or 1,
            "uptime_seconds": round(time.monotonic() - self._started_at, 1),
            "memory": _memory_telemetry(),
            "disk": {
                "total_bytes": disk.total,
                "free_bytes": disk.free,
                "used_percent": round(((disk.total - disk.free) / disk.total) * 100.0, 2) if disk.total else 0.0,
            },
            "active_monitors": int(active_monitors),
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }

    def get_status(self, *, active_monitors: int = 0) -> dict[str, Any]:
        cfg = asdict(self.get_config())
        if cfg["secret_token"]:
            cfg["secret_token"] = "***"
        return {
            "config": cfg,
            "telemetry": self.collect_telemetry(active_monitors=active_monitors),
            "last_heartbeat": self._last_result,
        }

    def send_heartbeat(
        self,
        *,
        active_monitors: int = 0,
        http_post: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        cfg = self.get_config()
        if not cfg.heartbeat_url:
            result = {
                "sent": False,
                "reason": "heartbeat_url_missing",
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }
            self._last_result = result
            return result

        payload = {
            "site_id": cfg.site_id or platform.node(),
            "telemetry": self.collect_telemetry(active_monitors=active_monitors),
        }
        headers = {"Content-Type": "application/json"}
        if cfg.secret_token:
            headers["Authorization"] = f"Bearer {cfg.secret_token}"

        poster = http_post or (lambda url, headers, json, timeout: httpx.post(url, headers=headers, json=json, timeout=timeout))
        try:
            resp = poster(cfg.heartbeat_url, headers=headers, json=payload, timeout=5.0)
            code = int(getattr(resp, "status_code", 200))
            result = {
                "sent": code < 400,
                "http_status": code,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }
        except Exception as exc:
            result = {
                "sent": False,
                "error": str(exc),
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }

        with self._lock:
            self._last_sent_ts = time.monotonic()
            self._last_result = result
        return result

    def maybe_send_heartbeat(
        self,
        *,
        active_monitors: int = 0,
        http_post: Callable[..., Any] | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            cfg = self._read_config_locked()
            if not cfg.enabled or not cfg.heartbeat_url:
                return None
            if self._last_sent_ts is not None and (time.monotonic() - self._last_sent_ts) < cfg.interval_seconds:
                return None
        return self.send_heartbeat(active_monitors=active_monitors, http_post=http_post)
