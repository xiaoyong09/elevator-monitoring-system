"""
报警服务，负责报警事件处理与通知。
"""

import queue
import threading
from dataclasses import dataclass
from datetime import datetime, time
from typing import Callable, Dict, List, Optional

from ..models.alarm import (
    Alarm,
    AlarmStatus,
    AlarmType,
    create_door_block_alarm,
    create_door_cycle_alarm,
    create_trap_alarm,
)
from ..repositories.alarm_repository import AlarmRepository
from .audit_service import append_audit_event
from .database import DatabaseService


@dataclass
class AlarmEvent:
    """报警事件"""

    alarm: Alarm
    event_type: str


class AlarmService:
    """报警服务"""

    def __init__(self, db_service: DatabaseService, alarm_repository=None):
        self.db = db_service
        self.alarm_repository = alarm_repository or AlarmRepository(db_service)
        self._subscribers: Dict[str, List[Callable]] = {}
        self._alarm_queue_maxsize = 512
        self._alarm_queue = queue.Queue(maxsize=self._alarm_queue_maxsize)
        self._alarm_queue_overflow_count = 0
        self._processing = False
        self._process_thread: Optional[threading.Thread] = None
        self._alarms_lock = threading.Lock()
        self._active_alarms: Dict[str, Alarm] = {}

    def start(self):
        if not self._processing:
            self._processing = True
            self._process_thread = threading.Thread(target=self._process_loop, daemon=True)
            self._process_thread.start()

    def stop(self):
        self._processing = False
        if self._process_thread:
            self._process_thread.join(timeout=2)

    def subscribe(self, event_type: str, callback: Callable):
        if event_type not in self._subscribers:
            self._subscribers[event_type] = []
        self._subscribers[event_type].append(callback)

    def _notify(self, event: AlarmEvent):
        for callback in self._subscribers.get(event.event_type, []):
            try:
                callback(event)
            except Exception as exc:
                print(f"Notify error: {exc}")

    def _process_loop(self):
        while self._processing:
            try:
                event = self._alarm_queue.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self._handle_alarm_event(event)
            except Exception as exc:
                print(f"Alarm event process error: {exc}")

    def _handle_alarm_event(self, event: AlarmEvent):
        if event.event_type == "created":
            self.alarm_repository.save(event.alarm)
            with self._alarms_lock:
                self._active_alarms[event.alarm.id] = event.alarm
        elif event.event_type == "resolved":
            self.alarm_repository.save(event.alarm)
            with self._alarms_lock:
                self._active_alarms.pop(event.alarm.id, None)
        elif event.event_type == "updated":
            self.alarm_repository.save(event.alarm)
            if event.alarm.status in [AlarmStatus.RESOLVED, AlarmStatus.CLOSED]:
                with self._alarms_lock:
                    self._active_alarms.pop(event.alarm.id, None)

        self._notify(event)

    def _enqueue_alarm_event(self, alarm: Alarm, event_type: str):
        if event_type == "created":
            with self._alarms_lock:
                self._active_alarms[alarm.id] = alarm
        event = AlarmEvent(alarm=alarm, event_type=event_type)
        try:
            self._alarm_queue.put_nowait(event)
        except queue.Full:
            self._alarm_queue_overflow_count += 1
            if self._alarm_queue_overflow_count <= 3 or self._alarm_queue_overflow_count % 100 == 0:
                print(
                    "Alarm event queue is full; processing synchronously "
                    f"(event={event_type}, maxsize={self._alarm_queue_maxsize})"
                )
            self._handle_alarm_event(event)

    def _record_alarm_audit(self, action: str, alarm: Alarm, *, handler: str = "", note: str = ""):
        try:
            from ..api.config import get_config
        except Exception:
            get_config = lambda: None  # noqa: E731

        append_audit_event(
            get_config(),
            request=None,
            action=action,
            resource_type="alarm",
            resource_id=alarm.id,
            resource_name=alarm.elevator_name,
            details={
                "elevator_id": alarm.elevator_id,
                "alarm_type": alarm.alarm_type.value,
                "status": alarm.status.value,
                "handler": handler,
                "has_note": bool(note),
            },
        )

    def create_trap_alarm(self, elevator) -> Alarm:
        alarm = create_trap_alarm(elevator)
        self._enqueue_alarm_event(alarm, "created")
        return alarm

    def create_door_block_alarm(self, elevator) -> Alarm:
        alarm = create_door_block_alarm(elevator)
        self._enqueue_alarm_event(alarm, "created")
        return alarm

    def create_door_cycle_alarm(self, elevator, cycle_count=None) -> Alarm:
        alarm = create_door_cycle_alarm(elevator, cycle_count=cycle_count)
        self._enqueue_alarm_event(alarm, "created")
        return alarm

    def create_ebike_alarm(self, elevator, *, description: str = "", detections: list | None = None) -> Alarm:
        import uuid
        from ..models.alarm import AlarmLevel, AlarmStatus

        alarm = Alarm(
            id=str(uuid.uuid4()),
            elevator_id=getattr(elevator, "id", ""),
            elevator_name=getattr(elevator, "name", "") or getattr(elevator, "id", ""),
            alarm_type=AlarmType.EBIKE,
            occurred_at=datetime.now(),
            level=AlarmLevel.CRITICAL,
            status=AlarmStatus.PENDING,
            description=description or "检测到电动车/电瓶车进入轿厢，已触发阻梯警示",
            location=getattr(elevator, "location", "") or "",
            extra_data={"ebike_detections": detections or []},
        )
        self._enqueue_alarm_event(alarm, "created")
        return alarm

    def resolve_alarm(self, alarm_id: str, handler: str = "", note: str = "") -> bool:
        with self._alarms_lock:
            alarm = self._active_alarms.get(alarm_id)
        if not alarm:
            alarm = self.alarm_repository.get(alarm_id)
        if not alarm:
            return False

        alarm.resolve()
        if handler:
            alarm.handler = handler
        if note:
            alarm.handle_note = note

        self.alarm_repository.save(alarm)
        with self._alarms_lock:
            self._active_alarms.pop(alarm.id, None)
        self._record_alarm_audit("alarm.resolve", alarm, handler=handler, note=note)
        self._enqueue_alarm_event(alarm, "resolved")
        return True

    def start_handle(self, alarm_id: str, handler: str = "", note: str = "") -> bool:
        alarm = self.alarm_repository.get(alarm_id)
        if not alarm:
            return False

        alarm.start_handle(handler, note)
        self.alarm_repository.save(alarm)
        with self._alarms_lock:
            self._active_alarms[alarm.id] = alarm
        self._record_alarm_audit("alarm.start_handle", alarm, handler=handler, note=note)
        self._enqueue_alarm_event(alarm, "updated")
        return True

    def close_alarm(self, alarm_id: str) -> bool:
        alarm = self.alarm_repository.get(alarm_id)
        if not alarm:
            return False

        alarm.close()
        self.alarm_repository.save(alarm)
        with self._alarms_lock:
            self._active_alarms.pop(alarm.id, None)
        self._record_alarm_audit("alarm.close", alarm)
        self._enqueue_alarm_event(alarm, "updated")
        return True

    def get_active_alarms(self) -> List[Alarm]:
        with self._alarms_lock:
            return list(self._active_alarms.values())

    def get_pending_alarms(self) -> List[Alarm]:
        return self.alarm_repository.pending()

    def get_alarm(self, alarm_id: str) -> Optional[Alarm]:
        return self.alarm_repository.get(alarm_id)

    def get_alarms(
        self,
        elevator_id: Optional[str] = None,
        status: Optional[AlarmStatus] = None,
        alarm_type: Optional[AlarmType] = None,
        start_date: str | None = None,
        end_date: str | None = None,
        limit: int = 100,
    ) -> List[Alarm]:
        return self.alarm_repository.list(
            elevator_id=elevator_id,
            status=status,
            alarm_type=alarm_type,
            start_date=self._parse_date_filter_value(start_date, is_end=False),
            end_date=self._parse_date_filter_value(end_date, is_end=True),
            limit=limit,
        )

    def get_stats(self, days: int = 30) -> Dict:
        return self.alarm_repository.stats(days)

    def get_trend(
        self,
        days: int = 7,
        *,
        elevator_id: Optional[str] = None,
        status: Optional[AlarmStatus] = None,
        alarm_type: Optional[AlarmType] = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> Dict:
        return self.alarm_repository.trend(
            days=days,
            elevator_id=elevator_id,
            status=status.value if status else None,
            alarm_type=alarm_type.value if alarm_type else None,
            start_date=self._parse_date_filter_value(start_date, is_end=False),
            end_date=self._parse_date_filter_value(end_date, is_end=True),
        )

    def _parse_date_filter_value(self, value: str | None, *, is_end: bool) -> datetime | None:
        normalized = str(value or "").strip()
        if not normalized:
            return None

        if len(normalized) == 10:
            try:
                day = datetime.strptime(normalized, "%Y-%m-%d").date()
            except ValueError:
                return None
            return datetime.combine(day, time.max if is_end else time.min)

        try:
            return datetime.fromisoformat(normalized)
        except ValueError:
            return None

    def check_alarm_exists(self, elevator_id: str, alarm_type: AlarmType) -> bool:
        with self._alarms_lock:
            for active in self._active_alarms.values():
                if (
                    active.elevator_id == elevator_id
                    and active.alarm_type == alarm_type
                    and active.status in (AlarmStatus.PENDING, AlarmStatus.HANDLING)
                ):
                    return True
        pending = self.alarm_repository.list(
            elevator_id=elevator_id,
            status=AlarmStatus.PENDING,
            alarm_type=alarm_type,
        )
        if pending:
            return True
        handling = self.alarm_repository.list(
            elevator_id=elevator_id,
            status=AlarmStatus.HANDLING,
            alarm_type=alarm_type,
        )
        return len(handling) > 0

    def update_alarm_location(self, alarm_id: str, latitude: float, longitude: float):
        alarm = self.alarm_repository.get(alarm_id)
        if alarm:
            alarm.extra_data["location"] = {
                "latitude": latitude,
                "longitude": longitude,
                "updated_at": datetime.now().isoformat(),
            }
            self._enqueue_alarm_event(alarm, "updated")
