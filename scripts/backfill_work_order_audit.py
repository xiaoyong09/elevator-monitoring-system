from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.models.config import SystemConfig
from backend.models.work_order import WorkOrder
from backend.services.audit_service import append_audit_event
from backend.services.database import DatabaseService


_ACTION_BY_TIMELINE_TYPE = {
    "created": "work_order.create",
    "assignment": "work_order.assign",
    "dispatch": "work_order.dispatch",
    "reminder": "work_order.remind",
    "note": "work_order.note",
    "status": "work_order.update_status",
}


def _normalize_text(value: object) -> str:
    return str(value or "").strip()


def _compact(payload: dict) -> dict:
    compact = {}
    for key, value in payload.items():
        if value in ("", None, []):
            continue
        compact[key] = value
    return compact


def _load_system_config(*, db_path: Path, config_path: Path | None = None, log_path: Path | None = None) -> SystemConfig:
    if config_path and config_path.exists():
        system_config = SystemConfig.load(str(config_path))
        setattr(system_config, "_config_path", str(config_path))
    else:
        system_config = SystemConfig()

    system_config.db_path = str(db_path)
    if log_path is not None:
        system_config.log_path = str(log_path)
    return system_config


def _get_log_path(system_config: SystemConfig) -> Path:
    configured = Path(system_config.log_path or "./logs")
    if configured.is_absolute():
        return configured / "audit.log"

    config_path = Path(getattr(system_config, "_config_path", ROOT / "config" / "system.json"))
    runtime_root = config_path.parent.parent if config_path.parent.name.lower() == "config" else config_path.parent
    return (runtime_root / configured / "audit.log").resolve()


def _read_existing_work_order_ids(system_config: SystemConfig) -> set[str]:
    log_path = _get_log_path(system_config)
    if not log_path.exists():
        return set()

    existing_ids: set[str] = set()
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if payload.get("resource_type") == "work_order" and payload.get("resource_id"):
            existing_ids.add(str(payload["resource_id"]))
    return existing_ids


def _build_common_details(work_order: WorkOrder, item: dict, *, status: str = "") -> dict:
    assignee_name = _normalize_text(
        item.get("to_assignee_name")
        or item.get("assignee_name")
        or work_order.assignee_name
    )
    return _compact({
        "alarm_id": work_order.alarm_id,
        "elevator_id": work_order.elevator_id,
        "elevator_name": work_order.elevator_name,
        "work_order_type": work_order.work_order_type,
        "status": status or item.get("to_status") or item.get("status") or work_order.status.value,
        "assignee_name": assignee_name,
        "message_status": item.get("message_status") or work_order.message_status.value,
        "message_error": item.get("message_error") or work_order.message_error,
        "message_id": item.get("message_id") or work_order.message_id,
        "operator_name": item.get("operator_name"),
        "note": item.get("note"),
        "from_status": item.get("from_status"),
        "to_status": item.get("to_status"),
        "from_assignee_id": item.get("from_assignee_id"),
        "from_assignee_name": item.get("from_assignee_name"),
        "to_assignee_id": item.get("to_assignee_id"),
        "to_assignee_name": item.get("to_assignee_name"),
        "notified": item.get("notified"),
        "success": item.get("success"),
        "trigger": item.get("trigger"),
        "backfilled": True,
        "backfill_source": "timeline",
    })


def _build_snapshot_create_event(work_order: WorkOrder) -> dict:
    return {
        "action": "work_order.create",
        "timestamp": work_order.created_at.isoformat() if work_order.created_at else None,
        "details": _compact({
            "alarm_id": work_order.alarm_id,
            "elevator_id": work_order.elevator_id,
            "elevator_name": work_order.elevator_name,
            "work_order_type": work_order.work_order_type,
            "status": work_order.status.value,
            "assignee_name": work_order.assignee_name,
            "message_status": work_order.message_status.value,
            "message_error": work_order.message_error,
            "message_id": work_order.message_id,
            "note": work_order.notes,
            "backfilled": True,
            "backfill_source": "snapshot",
        }),
    }


def _iter_backfill_events(work_order: WorkOrder) -> list[dict]:
    timeline = sorted(
        [item for item in list(work_order.timeline or []) if _ACTION_BY_TIMELINE_TYPE.get(item.get("type"))],
        key=lambda item: _normalize_text(item.get("at")),
    )
    events = []
    for item in timeline:
        action = _ACTION_BY_TIMELINE_TYPE[item["type"]]
        events.append({
            "action": action,
            "timestamp": item.get("at"),
            "details": _build_common_details(work_order, item),
        })

    if not events:
        return [_build_snapshot_create_event(work_order)]

    if events[0]["action"] != "work_order.create":
        events.insert(0, _build_snapshot_create_event(work_order))
    return events


def backfill_work_order_audit(
    *,
    db_path: str | Path,
    config_path: str | Path | None = None,
    log_path: str | Path | None = None,
    include_existing: bool = False,
) -> dict:
    db_path = Path(db_path)
    config_path = Path(config_path) if config_path else None
    log_path = Path(log_path) if log_path else None

    system_config = _load_system_config(
        db_path=db_path,
        config_path=config_path,
        log_path=log_path,
    )
    db_service = DatabaseService(str(db_path))
    work_orders = db_service.get_work_orders(limit=100000)
    existing_ids = _read_existing_work_order_ids(system_config)

    processed_count = 0
    skipped_existing_count = 0
    events_written = 0

    for work_order in work_orders:
        if not include_existing and work_order.id in existing_ids:
            skipped_existing_count += 1
            continue

        for event in _iter_backfill_events(work_order):
            append_audit_event(
                system_config,
                request=None,
                action=event["action"],
                resource_type="work_order",
                resource_id=work_order.id,
                resource_name=work_order.elevator_name or work_order.id,
                details=event["details"],
                timestamp=event["timestamp"],
            )
            events_written += 1

        processed_count += 1

    return {
        "work_order_count": len(work_orders),
        "processed_count": processed_count,
        "skipped_existing_count": skipped_existing_count,
        "events_written": events_written,
        "log_path": str(_get_log_path(system_config)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill missing work-order audit events from stored work-order timelines.")
    parser.add_argument("--db-path", default=str(ROOT / "data" / "elevator.db"))
    parser.add_argument("--config-path", default=str(ROOT / "config" / "system.json"))
    parser.add_argument("--log-path", default="")
    parser.add_argument("--include-existing", action="store_true")
    args = parser.parse_args(argv)

    result = backfill_work_order_audit(
        db_path=args.db_path,
        config_path=args.config_path or None,
        log_path=args.log_path or None,
        include_existing=args.include_existing,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
