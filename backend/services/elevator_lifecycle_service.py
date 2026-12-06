"""Business service for elevator whole-life records."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta
import uuid
from typing import Any, Dict, Iterable, List, Optional

from ..models.elevator_lifecycle import (
    ElevatorLifecycleEvent,
    ElevatorLifecycleStage,
    ElevatorLifecycleStatus,
)
from ..repositories.elevator_lifecycle_repository import ElevatorLifecycleRepository


LIFECYCLE_STAGE_LABELS = {
    ElevatorLifecycleStage.ONBOARDING.value: "建档接入",
    ElevatorLifecycleStage.CALIBRATION.value: "调试校准",
    ElevatorLifecycleStage.OPERATION.value: "投运运行",
    ElevatorLifecycleStage.MAINTENANCE.value: "维保",
    ElevatorLifecycleStage.INSPECTION.value: "年检",
    ElevatorLifecycleStage.INCIDENT.value: "异常处置",
    ElevatorLifecycleStage.SUSPENDED.value: "停用",
    ElevatorLifecycleStage.RETIRED.value: "报废",
}

LIFECYCLE_STATUS_LABELS = {
    ElevatorLifecycleStatus.PLANNED.value: "计划中",
    ElevatorLifecycleStatus.PENDING.value: "待处理",
    ElevatorLifecycleStatus.IN_PROGRESS.value: "处理中",
    ElevatorLifecycleStatus.COMPLETED.value: "已完成",
    ElevatorLifecycleStatus.CANCELLED.value: "已取消",
}

COMPLETED_LIFECYCLE_STATUSES = {
    ElevatorLifecycleStatus.COMPLETED.value,
    ElevatorLifecycleStatus.CANCELLED.value,
}


def _parse_datetime(value: Any | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _normalize_stage(value: Any) -> ElevatorLifecycleStage:
    return ElevatorLifecycleStage(str(value or "").strip())


def _normalize_status(value: Any) -> ElevatorLifecycleStatus:
    return ElevatorLifecycleStatus(str(value or ElevatorLifecycleStatus.PENDING.value).strip())


def _date_sort_value(value: datetime | None) -> float:
    return value.timestamp() if value else 0.0


class ElevatorLifecycleService:
    """Coordinates persisted lifecycle records with elevator context."""

    def __init__(
        self,
        db_service,
        *,
        elevator_service=None,
        alarm_service=None,
        work_order_service=None,
        repository=None,
    ):
        self.db = db_service
        self.elevator_service = elevator_service
        self.alarm_service = alarm_service
        self.work_order_service = work_order_service
        self.repository = repository or ElevatorLifecycleRepository(db_service)

    def _get_elevator(self, elevator_id: str):
        if not elevator_id:
            return None
        if self.elevator_service is not None:
            return self.elevator_service.get_elevator(elevator_id)
        return self.db.get_elevator(elevator_id)

    def _get_all_elevators(self):
        if self.elevator_service is not None:
            return self.elevator_service.get_all_elevators()
        return self.db.get_all_elevators()

    def _is_monitor_running(self, elevator_id: str) -> bool:
        if self.elevator_service is None:
            return False
        try:
            return bool(self.elevator_service.is_monitor_running(elevator_id))
        except Exception:
            return False

    def create_event(self, payload: Dict[str, Any]) -> ElevatorLifecycleEvent:
        elevator_id = str(payload.get("elevator_id") or "").strip()
        elevator = self._get_elevator(elevator_id)
        if not elevator:
            raise LookupError("elevator_not_found")

        now = datetime.now()
        status = _normalize_status(payload.get("status"))
        completed_at = _parse_datetime(payload.get("completed_at"))
        if status.value in COMPLETED_LIFECYCLE_STATUSES and completed_at is None:
            completed_at = now

        event = ElevatorLifecycleEvent(
            id=str(uuid.uuid4()),
            elevator_id=elevator_id,
            stage=_normalize_stage(payload.get("stage")),
            title=str(payload.get("title") or "").strip(),
            status=status,
            occurred_at=_parse_datetime(payload.get("occurred_at")),
            due_at=_parse_datetime(payload.get("due_at")),
            completed_at=completed_at,
            responsible_party=str(payload.get("responsible_party") or "").strip(),
            vendor=str(payload.get("vendor") or "").strip(),
            certificate_no=str(payload.get("certificate_no") or "").strip(),
            notes=str(payload.get("notes") or "").strip(),
            attachments=list(payload.get("attachments") or []),
            created_at=now,
            updated_at=now,
        )
        if not event.title:
            raise ValueError("title_required")
        self._normalize_terminal_dates(event, now=now)
        self._validate_event_dates(event)
        self.repository.save(event)
        return event

    def update_event(self, event_id: str, payload: Dict[str, Any]) -> ElevatorLifecycleEvent:
        event = self.repository.get(event_id)
        if not event:
            raise LookupError("event_not_found")

        if "elevator_id" in payload and payload["elevator_id"] is not None:
            elevator_id = str(payload["elevator_id"] or "").strip()
            if not self._get_elevator(elevator_id):
                raise LookupError("elevator_not_found")
            event.elevator_id = elevator_id

        if "stage" in payload and payload["stage"] is not None:
            event.stage = _normalize_stage(payload["stage"])
        if "status" in payload and payload["status"] is not None:
            event.status = _normalize_status(payload["status"])
            if event.status == ElevatorLifecycleStatus.COMPLETED and event.completed_at is None:
                event.completed_at = datetime.now()
        if "title" in payload and payload["title"] is not None:
            event.title = str(payload["title"] or "").strip()
            if not event.title:
                raise ValueError("title_required")

        for key in ("occurred_at", "due_at", "completed_at"):
            if key in payload:
                setattr(event, key, _parse_datetime(payload[key]))

        for key in ("responsible_party", "vendor", "certificate_no", "notes"):
            if key in payload and payload[key] is not None:
                setattr(event, key, str(payload[key] or "").strip())

        if "attachments" in payload and payload["attachments"] is not None:
            event.attachments = list(payload["attachments"] or [])

        event.updated_at = datetime.now()
        self._normalize_terminal_dates(event, now=event.updated_at)
        self._validate_event_dates(event)
        self.repository.save(event)
        return event

    def delete_event(self, event_id: str) -> ElevatorLifecycleEvent:
        event = self.repository.get(event_id)
        if not event:
            raise LookupError("event_not_found")
        if not self.repository.soft_delete(event_id):
            raise LookupError("event_not_found")
        event.is_deleted = True
        event.updated_at = datetime.now()
        return event

    def get_overview(self, filters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        filters = self._normalize_filters(filters or {})
        elevators = self._get_all_elevators()
        events = self.repository.list()
        events_by_elevator = self._group_events_by_elevator(events)
        items = [
            self._build_elevator_lifecycle_item(elevator, events_by_elevator.get(elevator.id, []))
            for elevator in elevators
        ]
        filtered_items = [item for item in items if self._matches_filters(item, filters)]
        risk_queue = self._build_risk_queue(filtered_items)

        return {
            "summary": self._build_summary(items, events),
            "items": filtered_items,
            "risk_queue": risk_queue,
            "applied_filters": filters,
            "stage_options": self.get_stage_options(),
            "status_options": self.get_status_options(),
        }

    def get_elevator_detail(self, elevator_id: str) -> Dict[str, Any]:
        elevator = self._get_elevator(elevator_id)
        if not elevator:
            raise LookupError("elevator_not_found")

        events = self.repository.list(elevator_id=elevator_id)
        item = self._build_elevator_lifecycle_item(elevator, events)
        return {
            "elevator": item["elevator"],
            "lifecycle": item,
            "events": [self.serialize_event(event) for event in events],
            "alarms": self._get_related_alarms(elevator_id),
            "work_orders": self._get_related_work_orders(elevator_id),
            "stage_options": self.get_stage_options(),
            "status_options": self.get_status_options(),
        }

    def get_stage_options(self) -> List[Dict[str, str]]:
        return [
            {"value": key, "label": label}
            for key, label in LIFECYCLE_STAGE_LABELS.items()
        ]

    def get_status_options(self) -> List[Dict[str, str]]:
        return [
            {"value": key, "label": label}
            for key, label in LIFECYCLE_STATUS_LABELS.items()
        ]

    def serialize_event(self, event: ElevatorLifecycleEvent) -> dict:
        payload = event.to_dict()
        payload["stage_label"] = LIFECYCLE_STAGE_LABELS.get(payload["stage"], payload["stage"])
        payload["status_label"] = LIFECYCLE_STATUS_LABELS.get(payload["status"], payload["status"])
        payload["due_state"] = self._get_due_state(event)
        payload["due_state_label"] = self._get_due_state_label(payload["due_state"])
        return payload

    def _normalize_filters(self, filters: Dict[str, Any]) -> Dict[str, str]:
        result = {
            "stage": str(filters.get("stage") or "").strip(),
            "status": str(filters.get("status") or "").strip(),
            "due_state": str(filters.get("due_state") or "").strip(),
            "keyword": str(filters.get("keyword") or "").strip(),
        }
        if result["stage"] and result["stage"] not in LIFECYCLE_STAGE_LABELS:
            result["stage"] = ""
        if result["status"] and result["status"] not in LIFECYCLE_STATUS_LABELS:
            result["status"] = ""
        if result["due_state"] not in {"", "overdue", "upcoming", "scheduled", "none", "completed"}:
            result["due_state"] = ""
        return result

    def _group_events_by_elevator(
        self,
        events: Iterable[ElevatorLifecycleEvent],
    ) -> Dict[str, List[ElevatorLifecycleEvent]]:
        grouped: Dict[str, List[ElevatorLifecycleEvent]] = defaultdict(list)
        for event in events:
            grouped[event.elevator_id].append(event)
        for event_list in grouped.values():
            event_list.sort(
                key=lambda item: (
                    _date_sort_value(item.occurred_at or item.due_at or item.created_at),
                    _date_sort_value(item.updated_at),
                ),
                reverse=True,
            )
        return grouped

    def _build_elevator_lifecycle_item(self, elevator, events: List[ElevatorLifecycleEvent]) -> dict:
        serialized_events = [self.serialize_event(event) for event in events]
        latest_event = serialized_events[0] if serialized_events else None
        next_due_event = self._find_next_due_event(events)
        serialized_next_due = self.serialize_event(next_due_event) if next_due_event else None
        current_stage = latest_event["stage"] if latest_event else self._infer_stage_from_elevator(elevator)
        due_state = serialized_next_due["due_state"] if serialized_next_due else "none"
        current_status = (
            serialized_next_due["status"]
            if serialized_next_due and due_state in {"overdue", "upcoming"}
            else (latest_event["status"] if latest_event else "inferred")
        )

        return {
            "elevator": self._serialize_elevator(elevator),
            "current_stage": current_stage,
            "current_stage_label": LIFECYCLE_STAGE_LABELS.get(current_stage, current_stage),
            "current_status": current_status,
            "current_status_label": LIFECYCLE_STATUS_LABELS.get(current_status, "台账推导"),
            "due_state": due_state,
            "due_state_label": self._get_due_state_label(due_state),
            "latest_event": latest_event,
            "next_due_event": serialized_next_due,
            "event_count": len(serialized_events),
            "completed_count": sum(1 for event in serialized_events if event["status"] == "completed"),
            "overdue_count": sum(1 for event in serialized_events if event["due_state"] == "overdue"),
            "upcoming_count": sum(1 for event in serialized_events if event["due_state"] == "upcoming"),
            "events": serialized_events,
        }

    def _serialize_elevator(self, elevator) -> dict:
        data = elevator.to_dict()
        data["is_online"] = self._is_monitor_running(elevator.id)
        return {
            "id": data.get("id", ""),
            "name": data.get("name", ""),
            "location": data.get("location", ""),
            "building": data.get("building", ""),
            "floor": data.get("floor", ""),
            "state": data.get("state", ""),
            "is_online": data.get("is_online", False),
            "assignee_id": data.get("assignee_id", ""),
            "rtsp_url": data.get("rtsp_url", ""),
            "created_at": data.get("created_at"),
            "updated_at": data.get("updated_at"),
        }

    def _infer_stage_from_elevator(self, elevator) -> str:
        if getattr(elevator, "rtsp_url", "") and getattr(elevator, "assignee_id", ""):
            return ElevatorLifecycleStage.OPERATION.value
        return ElevatorLifecycleStage.ONBOARDING.value

    def _find_next_due_event(
        self,
        events: List[ElevatorLifecycleEvent],
    ) -> Optional[ElevatorLifecycleEvent]:
        active = [
            event for event in events
            if event.due_at and event.status.value not in COMPLETED_LIFECYCLE_STATUSES
        ]
        if not active:
            return None
        return sorted(active, key=lambda item: (item.due_at, item.created_at))[0]

    def _normalize_terminal_dates(
        self,
        event: ElevatorLifecycleEvent,
        *,
        now: datetime,
    ) -> None:
        if event.status.value in COMPLETED_LIFECYCLE_STATUSES:
            if event.completed_at is None:
                event.completed_at = now
        else:
            event.completed_at = None

    def _validate_event_dates(self, event: ElevatorLifecycleEvent) -> None:
        if event.occurred_at and event.due_at and event.due_at.date() < event.occurred_at.date():
            raise ValueError("due_before_occurred")
        if (
            event.occurred_at
            and event.completed_at
            and event.completed_at.date() < event.occurred_at.date()
        ):
            raise ValueError("completed_before_occurred")

    def _get_due_state(self, event: ElevatorLifecycleEvent) -> str:
        if event.status.value in COMPLETED_LIFECYCLE_STATUSES:
            return "completed"
        if not event.due_at:
            return "none"
        today = datetime.now().date()
        due_date = event.due_at.date()
        if due_date < today:
            return "overdue"
        if due_date <= today + timedelta(days=30):
            return "upcoming"
        return "scheduled"

    def _get_due_state_label(self, due_state: str) -> str:
        return {
            "overdue": "已逾期",
            "upcoming": "30天内到期",
            "scheduled": "已排期",
            "completed": "已完成",
            "none": "无到期",
        }.get(due_state, "无到期")

    def _build_summary(
        self,
        items: List[dict],
        events: List[ElevatorLifecycleEvent],
    ) -> dict:
        serialized_events = [self.serialize_event(event) for event in events]
        return {
            "total_elevators": len(items),
            "event_count": len(events),
            "overdue_count": sum(1 for event in serialized_events if event["due_state"] == "overdue"),
            "upcoming_count": sum(1 for event in serialized_events if event["due_state"] == "upcoming"),
            "maintenance_due_count": sum(
                1
                for event in serialized_events
                if event["stage"] == "maintenance" and event["due_state"] in {"overdue", "upcoming"}
            ),
            "inspection_due_count": sum(
                1
                for event in serialized_events
                if event["stage"] == "inspection" and event["due_state"] in {"overdue", "upcoming"}
            ),
            "empty_record_count": sum(1 for item in items if item["event_count"] == 0),
        }

    def _build_risk_queue(self, items: List[dict]) -> List[dict]:
        risk_events = []
        for item in items:
            elevator = item["elevator"]
            for event in item["events"]:
                if event["due_state"] not in {"overdue", "upcoming"}:
                    continue
                risk_events.append({
                    "event": event,
                    "elevator": elevator,
                    "tone": "red" if event["due_state"] == "overdue" else "amber",
                })
        risk_events.sort(
            key=lambda item: (
                0 if item["event"]["due_state"] == "overdue" else 1,
                item["event"].get("due_at") or "",
                item["elevator"].get("name") or "",
            )
        )
        return risk_events[:8]

    def _matches_filters(self, item: dict, filters: Dict[str, str]) -> bool:
        if filters["stage"]:
            event_stages = {event["stage"] for event in item["events"]}
            if filters["stage"] != item["current_stage"] and filters["stage"] not in event_stages:
                return False

        if filters["status"]:
            event_statuses = {event["status"] for event in item["events"]}
            if filters["status"] != item["current_status"] and filters["status"] not in event_statuses:
                return False

        if filters["due_state"]:
            event_due_states = {event["due_state"] for event in item["events"]}
            if filters["due_state"] != item["due_state"] and filters["due_state"] not in event_due_states:
                return False

        if filters["keyword"]:
            keyword = filters["keyword"].lower()
            elevator = item["elevator"]
            haystack_parts = [
                elevator.get("id", ""),
                elevator.get("name", ""),
                elevator.get("location", ""),
                elevator.get("building", ""),
                elevator.get("floor", ""),
                item.get("current_stage_label", ""),
            ]
            for event in item["events"]:
                haystack_parts.extend([
                    event.get("title", ""),
                    event.get("responsible_party", ""),
                    event.get("vendor", ""),
                    event.get("certificate_no", ""),
                    event.get("notes", ""),
                ])
            if keyword not in " ".join(str(part or "") for part in haystack_parts).lower():
                return False

        return True

    def _get_related_alarms(self, elevator_id: str) -> List[dict]:
        try:
            alarms = self.db.get_alarms(elevator_id=elevator_id, limit=5)
        except Exception:
            return []
        return [
            {
                "id": alarm.id,
                "alarm_type": alarm.alarm_type.value,
                "status": alarm.status.value,
                "description": alarm.description,
                "occurred_at": alarm.occurred_at.isoformat() if alarm.occurred_at else None,
            }
            for alarm in alarms
        ]

    def _get_related_work_orders(self, elevator_id: str) -> List[dict]:
        try:
            work_orders = self.db.get_work_orders(limit=200)
        except Exception:
            return []
        matched = [item for item in work_orders if item.elevator_id == elevator_id][:5]
        return [
            {
                "id": item.id,
                "work_order_type": item.work_order_type,
                "status": item.status.value,
                "assignee_name": item.assignee_name,
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "updated_at": item.updated_at.isoformat() if item.updated_at else None,
            }
            for item in matched
        ]

    def clone_event_payload_for_audit(self, event: ElevatorLifecycleEvent) -> dict:
        payload = deepcopy(self.serialize_event(event))
        payload.pop("attachments", None)
        return payload
