"""Phase 3: Multi-site fleet heartbeat aggregator, SLA CSV report & 96333 payload builder."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import tempfile
import threading
from typing import Any


class FleetOpsService:
    """Aggregates multi-site edge telemetry, builds SLA reports, and formats 96333 emergency events."""

    def __init__(self, runtime_root: Path | str):
        self.runtime_root = Path(runtime_root)
        self.sites_path = self.runtime_root / "data" / "fleet_sites.json"
        self._lock = threading.Lock()

    def _read_sites(self) -> dict[str, dict[str, Any]]:
        if not self.sites_path.is_file():
            return {}
        try:
            data = json.loads(self.sites_path.read_text(encoding="utf-8-sig"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_sites(self, sites: dict[str, dict[str, Any]]) -> None:
        self.sites_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=self.sites_path.parent,
            prefix=".fleet-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            json.dump(sites, fh, ensure_ascii=False, indent=2)
            tmp_name = fh.name
        os.replace(tmp_name, self.sites_path)

    def record_site_heartbeat(
        self,
        site_id: str,
        telemetry: dict[str, Any],
        *,
        received_at: datetime | None = None,
    ) -> dict[str, Any]:
        def _to_int(val: Any, default: int = 0) -> int:
            try:
                return int(val or 0)
            except (TypeError, ValueError):
                return default

        def _to_float(val: Any, default: float = 0.0) -> float:
            try:
                return float(val or 0.0)
            except (TypeError, ValueError):
                return default

        tel = telemetry if isinstance(telemetry, dict) else {}
        clean_id = str(site_id or "").strip() or str(tel.get("hostname") or "default-site")
        now_iso = (received_at or datetime.now()).isoformat(timespec="seconds")
        record = {
            "site_id": clean_id,
            "hostname": str(tel.get("hostname") or clean_id),
            "platform": str(tel.get("platform") or ""),
            "active_monitors": _to_int(tel.get("active_monitors", 0)),
            "memory_percent": _to_float((tel.get("memory") or {}).get("percent", 0.0) if isinstance(tel.get("memory"), dict) else 0.0),
            "disk_used_percent": _to_float((tel.get("disk") or {}).get("used_percent", 0.0) if isinstance(tel.get("disk"), dict) else 0.0),
            "uptime_seconds": _to_float(tel.get("uptime_seconds", 0.0)),
            "last_seen_at": now_iso,
        }
        with self._lock:
            sites = self._read_sites()
            if clean_id not in sites and len(sites) >= 1000:
                oldest_id = min(sites.keys(), key=lambda k: str((sites[k] or {}).get("last_seen_at", "")))
                sites.pop(oldest_id, None)
            sites[clean_id] = record
            self._write_sites(sites)
        return record

    def get_fleet_overview(
        self,
        *,
        stale_after_seconds: int = 300,
        offline_after_seconds: int = 900,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = now or datetime.now()
        with self._lock:
            sites_raw = self._read_sites()
        site_rows: list[dict[str, Any]] = []
        online_count = 0
        total_monitors = 0
        max_disk = 0.0

        for site_id, info in sorted(sites_raw.items()):
            last_seen = info.get("last_seen_at", "")
            age_seconds = 999999
            if last_seen:
                try:
                    age_seconds = max(0, int((current - datetime.fromisoformat(last_seen)).total_seconds()))
                except ValueError:
                    age_seconds = 999999

            if age_seconds <= stale_after_seconds:
                status = "online"
                online_count += 1
            elif age_seconds <= offline_after_seconds:
                status = "stale"
            else:
                status = "offline"

            monitors = int(info.get("active_monitors", 0) or 0)
            disk_pct = float(info.get("disk_used_percent", 0.0) or 0.0)
            total_monitors += monitors
            max_disk = max(max_disk, disk_pct)

            site_rows.append(
                {
                    **info,
                    "site_id": site_id,
                    "status": status,
                    "age_seconds": age_seconds,
                }
            )

        return {
            "total_sites": len(site_rows),
            "online_sites": online_count,
            "offline_or_stale_sites": len(site_rows) - online_count,
            "total_active_monitors": total_monitors,
            "worst_disk_used_percent": round(max_disk, 2),
            "sites": site_rows,
        }

    def build_sla_report(
        self,
        alarms: list[Any],
        elevators: list[Any],
        *,
        days: int = 30,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = now or datetime.now()
        window_days = max(1, min(365, int(days)))
        cutoff = current - timedelta(days=window_days)

        by_type: dict[str, int] = {}
        by_elevator: dict[str, dict[str, Any]] = {}
        for el in elevators or []:
            el_dict = el.to_dict() if hasattr(el, "to_dict") else dict(el)
            el_id = str(el_dict.get("id", ""))
            if el_id:
                by_elevator[el_id] = {
                    "elevator_id": el_id,
                    "elevator_name": el_dict.get("name", el_id),
                    "total_alarms": 0,
                    "closed_alarms": 0,
                    "avg_response_seconds": 0.0,
                    "_durations": [],
                }

        total_alarms = 0
        closed_count = 0
        durations: list[float] = []

        for item in alarms or []:
            d = item.to_dict() if hasattr(item, "to_dict") else dict(item)
            occ_raw = d.get("occurred_at")
            if occ_raw:
                try:
                    occ_dt = datetime.fromisoformat(str(occ_raw)[:19])
                    if occ_dt < cutoff:
                        continue
                except ValueError:
                    pass

            total_alarms += 1
            atype = str(d.get("alarm_type") or "other")
            by_type[atype] = by_type.get(atype, 0) + 1

            status = str(d.get("status") or "pending").lower()
            is_closed = status in {"resolved", "closed"}
            if is_closed:
                closed_count += 1

            dur = float(d.get("duration_seconds") or 0)
            if dur <= 0 and d.get("resolved_at") and occ_raw:
                try:
                    dur = max(
                        0.0,
                        (datetime.fromisoformat(str(d["resolved_at"])[:19]) - datetime.fromisoformat(str(occ_raw)[:19])).total_seconds(),
                    )
                except ValueError:
                    dur = 0.0
            if dur > 0:
                durations.append(dur)

            el_id = str(d.get("elevator_id") or "")
            if el_id:
                bucket = by_elevator.setdefault(
                    el_id,
                    {
                        "elevator_id": el_id,
                        "elevator_name": d.get("elevator_name", el_id),
                        "total_alarms": 0,
                        "closed_alarms": 0,
                        "avg_response_seconds": 0.0,
                        "_durations": [],
                    },
                )
                bucket["total_alarms"] += 1
                if is_closed:
                    bucket["closed_alarms"] += 1
                if dur > 0:
                    bucket["_durations"].append(dur)

        per_elevator = []
        for bucket in by_elevator.values():
            durs = bucket.pop("_durations")
            bucket["avg_response_seconds"] = round(sum(durs) / len(durs), 1) if durs else 0.0
            bucket["closure_rate_percent"] = (
                round((bucket["closed_alarms"] / bucket["total_alarms"]) * 100.0, 1)
                if bucket["total_alarms"]
                else 100.0
            )
            per_elevator.append(bucket)

        closure_rate = round((closed_count / total_alarms) * 100.0, 1) if total_alarms else 100.0
        mttr = round(sum(durations) / len(durations), 1) if durations else 0.0

        return {
            "window_days": window_days,
            "generated_at": current.isoformat(timespec="seconds"),
            "total_elevators": len(elevators or []),
            "total_alarms": total_alarms,
            "closed_alarms": closed_count,
            "closure_rate_percent": closure_rate,
            "avg_response_seconds": mttr,
            "by_type": by_type,
            "elevators": per_elevator,
        }

    @staticmethod
    def _safe_csv_cell(value: Any) -> Any:
        if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
            return f"'{value}"
        return value

    @staticmethod
    def export_sla_csv(report: dict[str, Any]) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["统计周期(天)", "统计时间", "接入梯数", "总告警数", "已闭环数", "闭环率(%)", "平均响应MTTR(秒)"])
        writer.writerow([
            report.get("window_days", 30),
            FleetOpsService._safe_csv_cell(report.get("generated_at", "")),
            report.get("total_elevators", 0),
            report.get("total_alarms", 0),
            report.get("closed_alarms", 0),
            report.get("closure_rate_percent", 100.0),
            report.get("avg_response_seconds", 0.0),
        ])
        writer.writerow([])
        writer.writerow(["电梯ID", "电梯名称", "告警总数", "已闭环数", "闭环率(%)", "平均响应(秒)"])
        for row in report.get("elevators", []):
            writer.writerow([
                FleetOpsService._safe_csv_cell(row.get("elevator_id", "")),
                FleetOpsService._safe_csv_cell(row.get("elevator_name", "")),
                row.get("total_alarms", 0),
                row.get("closed_alarms", 0),
                row.get("closure_rate_percent", 100.0),
                row.get("avg_response_seconds", 0.0),
            ])
        return ("\ufeff" + buf.getvalue()).encode("utf-8")

    @staticmethod
    def build_96333_event(alarm_dict: dict[str, Any], elevator_dict: dict[str, Any] | None = None) -> dict[str, Any]:
        el = elevator_dict or {}
        type_map = {
            "trap": "01_PASSENGER_TRAPPED",
            "door_block": "02_DOOR_ABNORMAL",
            "door_cycle": "03_DOOR_CYCLE_FAULT",
            "ebike": "04_EBIKE_HAZARD",
            "offline": "90_DEVICE_OFFLINE",
        }
        raw_type = str(alarm_dict.get("alarm_type") or "other")
        return {
            "protocol": "CN-ELEVATOR-96333-V1",
            "event_id": str(alarm_dict.get("id") or ""),
            "event_code": type_map.get(raw_type, "99_OTHER_ALERT"),
            "alarm_type": raw_type,
            "severity": str(alarm_dict.get("level") or "warning"),
            "elevator_id": str(alarm_dict.get("elevator_id") or el.get("id") or ""),
            "elevator_name": str(alarm_dict.get("elevator_name") or el.get("name") or ""),
            "building": str(el.get("building") or ""),
            "location": str(alarm_dict.get("location") or el.get("location") or ""),
            "occurred_at": str(alarm_dict.get("occurred_at") or ""),
            "status": str(alarm_dict.get("status") or "pending"),
            "description": str(alarm_dict.get("description") or ""),
        }
