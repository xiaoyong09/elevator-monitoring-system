"""Phase 1: Disk retention auto-cleanup & scheduled hot SQLite backup service."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
from typing import Any


@dataclass
class StoragePolicy:
    auto_cleanup_enabled: bool = True
    evidence_retention_days: int = 30
    log_retention_days: int = 14
    backup_retention_count: int = 14
    disk_warning_percent: float = 82.0
    disk_critical_percent: float = 92.0
    scheduled_backup_enabled: bool = True
    backup_interval_hours: int = 24

    def normalized(self) -> "StoragePolicy":
        def _to_int(val: Any, default: int) -> int:
            try:
                return int(val)
            except (TypeError, ValueError):
                return default

        def _to_float(val: Any, default: float) -> float:
            try:
                return float(val)
            except (TypeError, ValueError):
                return default

        warn = max(50.0, min(95.0, _to_float(self.disk_warning_percent, 82.0)))
        crit = max(warn + 2.0, min(98.0, _to_float(self.disk_critical_percent, 92.0)))
        return StoragePolicy(
            auto_cleanup_enabled=bool(self.auto_cleanup_enabled),
            evidence_retention_days=max(1, min(3650, _to_int(self.evidence_retention_days, 30))),
            log_retention_days=max(1, min(365, _to_int(self.log_retention_days, 14))),
            backup_retention_count=max(1, min(200, _to_int(self.backup_retention_count, 14))),
            disk_warning_percent=round(warn, 1),
            disk_critical_percent=round(crit, 1),
            scheduled_backup_enabled=bool(self.scheduled_backup_enabled),
            backup_interval_hours=max(1, min(720, _to_int(self.backup_interval_hours, 24))),
        )


def _dir_size_bytes(directory: Path) -> tuple[int, int]:
    if not directory.exists():
        return 0, 0
    total = 0
    count = 0
    for item in directory.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
                count += 1
            except OSError:
                continue
    return total, count


class StorageMaintenanceService:
    """Manages disk quota enforcement, expired evidence/log cleanup, and SQLite hot backups."""

    def __init__(
        self,
        runtime_root: Path | str,
        *,
        db_path: Path | str | None = None,
        config_path: Path | str | None = None,
    ):
        self.runtime_root = Path(runtime_root)
        self.data_dir = self.runtime_root / "data"
        self.logs_dir = self.runtime_root / "logs"
        self.backups_dir = self.data_dir / "backups"
        self.policy_path = self.data_dir / "storage_policy.json"
        self.state_path = self.data_dir / "storage_maintenance_state.json"
        self.db_path = Path(db_path) if db_path else (self.data_dir / "elevator.db")
        self.config_path = Path(config_path) if config_path else (self.runtime_root / "config" / "system.json")
        self._lock = threading.Lock()
        self._last_cleanup_check_ts: float | None = None

    @staticmethod
    def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.stem}-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            tmp_name = fh.name
        os.replace(tmp_name, path)

    def _get_policy_locked(self) -> StoragePolicy:
        if not self.policy_path.is_file():
            return StoragePolicy()
        try:
            raw = json.loads(self.policy_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return StoragePolicy()
        allowed = {k: raw[k] for k in StoragePolicy().__dict__.keys() if k in (raw or {})}
        return StoragePolicy(**allowed).normalized()

    def get_policy(self) -> StoragePolicy:
        with self._lock:
            return self._get_policy_locked()

    def update_policy(self, updates: dict[str, Any]) -> StoragePolicy:
        with self._lock:
            current = asdict(self._get_policy_locked())
            for key in StoragePolicy().__dict__.keys():
                if key in updates and updates[key] is not None:
                    current[key] = updates[key]
            policy = StoragePolicy(**current).normalized()
            self._write_json_atomic(self.policy_path, asdict(policy))
            return policy

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.is_file():
            return {}
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_state(self, state: dict[str, Any]) -> None:
        self._write_json_atomic(self.state_path, state)

    def _list_backups_locked(self) -> list[dict[str, Any]]:
        if not self.backups_dir.is_dir():
            return []
        staged: list[tuple[float, Path, os.stat_result]] = []
        for path in self.backups_dir.glob("backup-*.zip"):
            try:
                if not path.is_file():
                    continue
                st = path.stat()
            except OSError:
                continue
            staged.append((st.st_mtime, path, st))
        staged.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "filename": path.name,
                "path": str(path),
                "size_bytes": st.st_size,
                "created_at": datetime.fromtimestamp(mtime).isoformat(timespec="seconds"),
            }
            for mtime, path, st in staged
        ]

    def list_backups(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._list_backups_locked()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            policy = self._get_policy_locked()
            state = self._read_state()
            backups = self._list_backups_locked()[:20]
        target = self.data_dir if self.data_dir.exists() else self.runtime_root
        target.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(target)
        used_percent = round((usage.used / usage.total) * 100.0, 2) if usage.total else 0.0

        data_bytes, data_files = _dir_size_bytes(self.data_dir)
        logs_bytes, logs_files = _dir_size_bytes(self.logs_dir)
        backups_bytes, backups_files = _dir_size_bytes(self.backups_dir)
        evidence_bytes, evidence_files = _dir_size_bytes(self.data_dir / "evidence")
        snapshots_bytes, snapshots_files = _dir_size_bytes(self.data_dir / "snapshots")
        alarm_media_bytes, alarm_media_files = _dir_size_bytes(self.logs_dir / "alarms")

        if used_percent >= policy.disk_critical_percent:
            disk_health = "critical"
        elif used_percent >= policy.disk_warning_percent:
            disk_health = "warning"
        else:
            disk_health = "healthy"

        return {
            "disk": {
                "path": str(target),
                "total_bytes": usage.total,
                "used_bytes": usage.used,
                "free_bytes": usage.free,
                "used_percent": used_percent,
                "health": disk_health,
            },
            "directories": {
                "data": {"bytes": data_bytes, "files": data_files},
                "logs": {"bytes": logs_bytes, "files": logs_files},
                "backups": {"bytes": backups_bytes, "files": backups_files},
                "evidence": {
                    "bytes": evidence_bytes + snapshots_bytes + alarm_media_bytes,
                    "files": evidence_files + snapshots_files + alarm_media_files,
                },
            },
            "policy": asdict(policy),
            "backups": backups,
            "last_backup": state.get("last_backup"),
            "last_cleanup": state.get("last_cleanup"),
        }

    def _create_backup_locked(self, *, reason: str = "manual") -> dict[str, Any]:
        policy = self._get_policy_locked()
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        archive_path = self.backups_dir / f"backup-{stamp}.zip"
        counter = 1
        while archive_path.exists():
            archive_path = self.backups_dir / f"backup-{stamp}-{counter}.zip"
            counter += 1

        with tempfile.TemporaryDirectory(prefix="elv-backup-") as tmp_dir:
            tmp_root = Path(tmp_dir)
            db_included = False
            if self.db_path.is_file():
                hot_db = tmp_root / "elevator.db"
                src_conn = sqlite3.connect(str(self.db_path), timeout=5.0)
                dst_conn = sqlite3.connect(str(hot_db))
                try:
                    src_conn.backup(dst_conn)
                finally:
                    dst_conn.close()
                    src_conn.close()
                db_included = True

            manifest = {
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "reason": reason,
                "db_included": db_included,
                "config_included": self.config_path.is_file(),
            }
            manifest_path = tmp_root / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

            staged_zip = self.backups_dir / f".{archive_path.name}.tmp"
            try:
                with zipfile.ZipFile(staged_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    zf.write(manifest_path, arcname="manifest.json")
                    if db_included:
                        zf.write(tmp_root / "elevator.db", arcname="data/elevator.db")
                    if self.config_path.is_file():
                        zf.write(self.config_path, arcname="config/system.json")
                    for cfg_name in (
                        "storage_policy.json",
                        "ebike_config.json",
                        "watchdog_config.json",
                        "escalation_config.json",
                        "fleet_sites.json",
                        ".vault.key",
                        "models/manifest.json",
                    ):
                        cfg_file = self.data_dir / cfg_name
                        if cfg_file.is_file():
                            zf.write(cfg_file, arcname=f"data/{cfg_name}")
                os.replace(staged_zip, archive_path)
            except Exception:
                if staged_zip.exists():
                    staged_zip.unlink(missing_ok=True)
                raise

        pruned = self._prune_backups_locked(policy.backup_retention_count)
        record = {
            "filename": archive_path.name,
            "path": str(archive_path),
            "size_bytes": archive_path.stat().st_size,
            "reason": reason,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "pruned_old_backups": pruned,
        }
        state = self._read_state()
        state["last_backup"] = record
        self._write_state(state)
        return record

    def create_backup(self, *, reason: str = "manual") -> dict[str, Any]:
        with self._lock:
            return self._create_backup_locked(reason=reason)

    def _prune_backups_locked(self, keep_count: int) -> int:
        if not self.backups_dir.is_dir():
            return 0
        candidates: list[tuple[float, Path]] = []
        for path in self.backups_dir.glob("backup-*.zip"):
            try:
                if not path.is_file():
                    continue
                candidates.append((path.stat().st_mtime, path))
            except OSError:
                continue
        candidates.sort(key=lambda item: item[0], reverse=True)
        removed = 0
        for _, stale in candidates[keep_count:]:
            try:
                stale.unlink()
                removed += 1
            except OSError:
                continue
        return removed

    def _run_cleanup_locked(self, *, force_critical: bool = False) -> dict[str, Any]:
        policy = self._get_policy_locked()
        now_ts = time.time()
        evidence_cutoff = now_ts - policy.evidence_retention_days * 86400.0
        log_cutoff = now_ts - policy.log_retention_days * 86400.0

        removed_files = 0
        freed_bytes = 0

        # 1. Expired evidence & snapshot artifacts (including logs/alarms media)
        evidence_candidates: list[Path] = []
        for sub in (
            self.data_dir / "evidence",
            self.data_dir / "snapshots",
            self.data_dir / "field-evidence",
            self.logs_dir / "alarms",
        ):
            if not sub.is_dir():
                continue
            for path in sub.rglob("*"):
                if not path.is_file():
                    continue
                try:
                    st = path.stat()
                except OSError:
                    continue
                evidence_candidates.append(path)
                if st.st_mtime < evidence_cutoff:
                    try:
                        path.unlink()
                        removed_files += 1
                        freed_bytes += st.st_size
                    except OSError:
                        continue

        # 2. Expired rotated logs (keep active logs and report files intact)
        if self.logs_dir.is_dir():
            for path in self.logs_dir.iterdir():
                if not path.is_file():
                    continue
                if path.name in {"deployment-preflight.json", "server.log"}:
                    continue
                is_rotated_log = ".log." in path.name or path.suffix.lower() == ".gz"
                if not is_rotated_log:
                    continue
                try:
                    st = path.stat()
                except OSError:
                    continue
                if st.st_mtime < log_cutoff:
                    try:
                        path.unlink()
                        removed_files += 1
                        freed_bytes += st.st_size
                    except OSError:
                        continue

        # 3. Critical disk safeguard: trim oldest remaining evidence if above critical watermark
        target = self.data_dir if self.data_dir.exists() else self.runtime_root
        target.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(target)
        used_percent = (usage.used / usage.total) * 100.0 if usage.total else 0.0
        if force_critical or used_percent >= policy.disk_critical_percent:
            remaining = [p for p in evidence_candidates if p.exists()]

            def _safe_mtime(path: Path) -> float:
                try:
                    return path.stat().st_mtime
                except OSError:
                    return 0.0

            remaining.sort(key=_safe_mtime)
            trim_limit = max(1, len(remaining) // 4) if remaining else 0
            for path in remaining[:trim_limit]:
                try:
                    size = path.stat().st_size
                    path.unlink()
                    removed_files += 1
                    freed_bytes += size
                except OSError:
                    continue

        pruned_backups = self._prune_backups_locked(policy.backup_retention_count)
        record = {
            "ran_at": datetime.now().isoformat(timespec="seconds"),
            "removed_files": removed_files,
            "freed_bytes": freed_bytes,
            "pruned_backups": pruned_backups,
        }
        state = self._read_state()
        state["last_cleanup"] = record
        self._write_state(state)
        return record

    def run_cleanup(self, *, force_critical: bool = False) -> dict[str, Any]:
        with self._lock:
            return self._run_cleanup_locked(force_critical=force_critical)

    def maybe_run_scheduled(self, *, now: datetime | None = None) -> dict[str, Any]:
        with self._lock:
            policy = self._get_policy_locked()
            current_dt = now or datetime.now()
            results: dict[str, Any] = {"cleanup": None, "backup": None}

            if policy.auto_cleanup_enabled and (
                self._last_cleanup_check_ts is None
                or (time.monotonic() - self._last_cleanup_check_ts) >= 3600.0
            ):
                self._last_cleanup_check_ts = time.monotonic()
                results["cleanup"] = self._run_cleanup_locked()

            if policy.scheduled_backup_enabled:
                state = self._read_state()
                last_backup = state.get("last_backup") or {}
                due = True
                created_str = last_backup.get("created_at")
                if created_str:
                    try:
                        last_dt = datetime.fromisoformat(created_str)
                        due = (current_dt - last_dt) >= timedelta(hours=policy.backup_interval_hours)
                    except ValueError:
                        due = True
                if due:
                    results["backup"] = self._create_backup_locked(reason="scheduled")

            return results
