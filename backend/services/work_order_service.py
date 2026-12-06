import uuid
from datetime import datetime, time, timedelta

from ..models.work_order import (
    WorkOrder,
    WorkOrderMessageStatus,
    WorkOrderStatus,
    normalize_work_order_status,
)
from ..repositories.assignee_repository import AssigneeRepository
from ..repositories.work_order_repository import WorkOrderRepository
from .audit_service import append_audit_event
from .database import DatabaseService
from .wechat_push_service import WeChatPushService


class WorkOrderService:
    SUPPORTED_DATE_FIELDS = {"activity", "created_at", "last_reminded_at", "resolved_at"}
    VIRTUAL_STATUS_FILTER_OPEN = "open"
    TIMEOUT_MINUTES_BY_STATUS = {
        WorkOrderStatus.PENDING: 10,
        WorkOrderStatus.NOTIFIED: 15,
        WorkOrderStatus.HANDLING: 30,
    }
    ALLOWED_STATUS_TRANSITIONS = {
        WorkOrderStatus.PENDING: {WorkOrderStatus.HANDLING},
        WorkOrderStatus.NOTIFIED: {WorkOrderStatus.HANDLING},
        WorkOrderStatus.HANDLING: {WorkOrderStatus.RESOLVED},
        WorkOrderStatus.RESOLVED: {WorkOrderStatus.CLOSED},
        WorkOrderStatus.CLOSED: set(),
        WorkOrderStatus.BLOCKED: {WorkOrderStatus.PENDING, WorkOrderStatus.NOTIFIED},
    }

    def __init__(
        self,
        db_service: DatabaseService | None,
        config=None,
        work_order_repository=None,
        assignee_repository=None,
    ):
        self.db = db_service
        self.work_order_repository = work_order_repository or WorkOrderRepository(db_service)
        self.assignee_repository = assignee_repository or AssigneeRepository(db_service)
        self.config = config
        self.wechat_push_service = WeChatPushService(config) if config else None

    def create_work_order(
        self,
        alarm,
        assignee=None,
        request=None,
    ) -> WorkOrder:
        now = datetime.now()
        work_order = WorkOrder(
            id=str(uuid.uuid4()),
            alarm_id=alarm.id,
            elevator_id=alarm.elevator_id,
            elevator_name=alarm.elevator_name,
            work_order_type=alarm.alarm_type.value,
            assignee_id=assignee.id if assignee else "",
            assignee_name=assignee.name if assignee else "",
            wechat_openid=assignee.wechat_openid if assignee else "",
            snapshot_path=alarm.images[0] if alarm.images else "",
            created_at=now,
            updated_at=now,
        )
        self._append_timeline_event(
            work_order,
            "created",
            note=f"由报警 {alarm.id} 自动创建工单",
        )
        if assignee:
            self._dispatch_notification(
                work_order,
                event_type="dispatch",
                request=request,
                trigger="create_dispatch",
            )
        else:
            work_order.status = WorkOrderStatus.BLOCKED
            work_order.message_status = WorkOrderMessageStatus.PENDING
            work_order.message_error = "missing_assignee"
        self._record_work_order_audit(
            work_order,
            request=request,
            action="work_order.create",
            details={"trigger": "alarm"},
        )
        self.work_order_repository.save(work_order)
        return work_order

    def get_work_order(self, work_order_id: str):
        return self.work_order_repository.get(work_order_id)

    def get_work_orders(
        self,
        limit: int = 100,
        alarm_id: str | None = None,
        elevator_id: str | None = None,
        assignee_id: str | None = None,
        status: str | None = None,
        date_field: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ):
        if status:
            status = self._normalize_status_filter(status)
        normalized_date_field = self._normalize_date_field(date_field)
        return self.work_order_repository.list(
            limit=limit,
            alarm_id=alarm_id,
            elevator_id=str(elevator_id or "").strip() or None,
            assignee_id=assignee_id,
            status=status,
            date_field=normalized_date_field,
            start_date=self._parse_date_filter_value(start_date, is_end=False),
            end_date=self._parse_date_filter_value(end_date, is_end=True),
        )

    def _normalize_status_filter(self, value: str | None) -> str:
        normalized_status = str(value or "").strip().lower()
        if normalized_status == self.VIRTUAL_STATUS_FILTER_OPEN:
            return self.VIRTUAL_STATUS_FILTER_OPEN
        return normalize_work_order_status(normalized_status).value

    def serialize_work_order(self, work_order: WorkOrder) -> dict:
        payload = work_order.to_dict()
        timeout_minutes = self.TIMEOUT_MINUTES_BY_STATUS.get(work_order.status)
        timeout_due_at_dt = self._get_timeout_due_at(work_order)
        timeout_due_at = timeout_due_at_dt.isoformat() if timeout_due_at_dt else None
        is_overdue = self._is_overdue(work_order, timeout_due_at_dt=timeout_due_at_dt)
        payload["timeout_minutes"] = timeout_minutes or 0
        payload["timeout_due_at"] = timeout_due_at
        payload["is_overdue"] = is_overdue
        return payload

    def run_overdue_reminders(
        self,
        *,
        limit: int = 1000,
        note: str = "工单超时自动提醒",
        operator_name: str = "system:auto-reminder",
    ) -> dict:
        processed_ids: list[str] = []
        failed_items: list[dict] = []
        skipped_items: list[dict] = []

        if not self._is_auto_reminder_enabled() or self._is_within_auto_reminder_quiet_hours():
            return {
                "processed_count": 0,
                "processed_ids": [],
                "failed_count": 0,
                "failed_items": [],
                "skipped_count": 0,
                "skipped_items": [],
            }

        for work_order in self.get_work_orders(limit=limit):
            if work_order.status not in self.TIMEOUT_MINUTES_BY_STATUS:
                continue
            if not self._is_overdue(work_order):
                continue
            blocker = self._get_auto_reminder_blocker(work_order)
            if blocker:
                skipped_items.append({
                    "id": work_order.id,
                    "reason": blocker,
                })
                continue
            try:
                reminded_work_order = self.remind_work_order(
                    work_order.id,
                    note=note,
                    operator_name=operator_name,
                )
                if reminded_work_order.message_status == WorkOrderMessageStatus.SUCCESS:
                    processed_ids.append(work_order.id)
                else:
                    failed_items.append({
                        "id": work_order.id,
                        "error": reminded_work_order.message_error or "message_delivery_failed",
                    })
            except Exception as exc:
                failed_items.append({
                    "id": work_order.id,
                    "error": str(exc),
                })

        return {
            "processed_count": len(processed_ids),
            "processed_ids": processed_ids,
            "failed_count": len(failed_items),
            "failed_items": failed_items,
            "skipped_count": len(skipped_items),
            "skipped_items": skipped_items,
        }

    def assign_work_order(
        self,
        work_order_id: str,
        *,
        assignee_id: str,
        notify: bool = True,
        note: str = "",
        operator_name: str = "",
        request=None,
    ) -> WorkOrder:
        work_order = self._require_work_order(work_order_id)
        if work_order.status == WorkOrderStatus.CLOSED:
            raise ValueError("closed_work_order_cannot_be_reassigned")
        assignee = self.assignee_repository.get(assignee_id)
        if assignee is None:
            raise LookupError("assignee_not_found")

        previous_assignee_id = work_order.assignee_id
        previous_assignee_name = work_order.assignee_name
        work_order.assignee_id = assignee.id
        work_order.assignee_name = assignee.name
        work_order.wechat_openid = assignee.wechat_openid
        
        # 从 BLOCKED 状态分配责任人时自动转换状态
        if work_order.status == WorkOrderStatus.BLOCKED:
            work_order.status = WorkOrderStatus.NOTIFIED if notify else WorkOrderStatus.PENDING
            work_order.message_error = ""  # 清除错误信息
        
        self._set_latest_note(work_order, note)
        self._append_timeline_event(
            work_order,
            "assignment",
            operator_name=operator_name,
            note=note,
            from_assignee_id=previous_assignee_id,
            from_assignee_name=previous_assignee_name,
            to_assignee_id=assignee.id,
            to_assignee_name=assignee.name,
            notified=bool(notify),
        )
        if notify:
            self._dispatch_notification(
                work_order,
                event_type="dispatch",
                operator_name=operator_name,
                note=note,
                request=request,
                trigger="assign_dispatch",
            )
        else:
            self._touch(work_order)
        self._record_work_order_audit(
            work_order,
            request=request,
            action="work_order.assign",
            details={
                "operator_name": operator_name,
                "note": note,
                "from_assignee_id": previous_assignee_id,
                "from_assignee_name": previous_assignee_name,
                "to_assignee_id": assignee.id,
                "to_assignee_name": assignee.name,
                "notified": bool(notify),
            },
        )
        self.work_order_repository.save(work_order)
        return work_order

    def transition_work_order(
        self,
        work_order_id: str,
        *,
        status: str,
        note: str = "",
        operator_name: str = "",
        request=None,
    ) -> WorkOrder:
        work_order = self._require_work_order(work_order_id)
        target_status = normalize_work_order_status(status)
        if target_status != work_order.status:
            allowed_targets = self.ALLOWED_STATUS_TRANSITIONS.get(work_order.status, set())
            if target_status not in allowed_targets:
                raise ValueError("invalid_status_transition")
        previous_status = work_order.status
        work_order.status = target_status
        if target_status == WorkOrderStatus.RESOLVED:
            work_order.resolved_at = datetime.now()
        self._touch(work_order)
        self._set_latest_note(work_order, note)
        self._append_timeline_event(
            work_order,
            "status",
            operator_name=operator_name,
            note=note,
            from_status=previous_status.value,
            to_status=target_status.value,
        )
        self._record_work_order_audit(
            work_order,
            request=request,
            action="work_order.update_status",
            details={
                "operator_name": operator_name,
                "note": note,
                "from_status": previous_status.value,
                "to_status": target_status.value,
            },
        )
        self.work_order_repository.save(work_order)
        return work_order

    def add_note(
        self,
        work_order_id: str,
        *,
        note: str,
        operator_name: str = "",
        request=None,
    ) -> WorkOrder:
        work_order = self._require_work_order(work_order_id)
        if work_order.status == WorkOrderStatus.CLOSED:
            raise ValueError("closed_work_order_cannot_be_noted")
        cleaned_note = str(note or "").strip()
        if not cleaned_note:
            raise ValueError("note_required")
        self._set_latest_note(work_order, cleaned_note)
        self._touch(work_order)
        self._append_timeline_event(
            work_order,
            "note",
            operator_name=operator_name,
            note=cleaned_note,
        )
        self._record_work_order_audit(
            work_order,
            request=request,
            action="work_order.note",
            details={
                "operator_name": operator_name,
                "note": cleaned_note,
            },
        )
        self.work_order_repository.save(work_order)
        return work_order

    def remind_work_order(
        self,
        work_order_id: str,
        *,
        note: str = "",
        operator_name: str = "",
        request=None,
    ) -> WorkOrder:
        work_order = self._require_work_order(work_order_id)
        if work_order.status == WorkOrderStatus.CLOSED:
            raise ValueError("closed_work_order_cannot_be_reminded")
        self._set_latest_note(work_order, note)
        push_result = self._dispatch_notification(
            work_order,
            event_type="reminder",
            operator_name=operator_name,
            note=note,
            request=request,
            trigger="auto_reminder" if operator_name == "system:auto-reminder" else "manual_reminder",
        )
        if push_result.get("success"):
            work_order.reminder_count = int(work_order.reminder_count or 0) + 1
            work_order.last_reminded_at = datetime.now()
            self._touch(work_order)
        self.work_order_repository.save(work_order)
        return work_order

    def _dispatch_notification(
        self,
        work_order: WorkOrder,
        *,
        event_type: str,
        operator_name: str = "",
        note: str = "",
        request=None,
        trigger: str = "",
    ) -> dict:
        if self.wechat_push_service:
            push_result = self.wechat_push_service.send_work_order_notification(work_order)
        else:
            push_result = {
                "success": False,
                "message_status": WorkOrderMessageStatus.FAILED,
                "message_error": "wechat_service_unavailable",
                "message_id": "",
            }
        message_status = push_result["message_status"]
        if isinstance(message_status, str):
            message_status = WorkOrderMessageStatus(message_status)
        work_order.message_status = message_status
        work_order.message_error = push_result["message_error"]
        work_order.message_id = push_result["message_id"]
        if push_result.get("success") and work_order.status == WorkOrderStatus.PENDING:
            work_order.status = WorkOrderStatus.NOTIFIED
        if push_result.get("success") or event_type != "reminder":
            self._touch(work_order)
        self._append_timeline_event(
            work_order,
            event_type,
            operator_name=operator_name,
            note=note,
            success=bool(push_result.get("success")),
            message_status=work_order.message_status.value,
            message_error=work_order.message_error,
            message_id=work_order.message_id,
        )
        self._record_work_order_audit(
            work_order,
            request=request,
            action="work_order.remind" if event_type == "reminder" else "work_order.dispatch",
            result="success" if push_result.get("success") else "failed",
            details={
                "operator_name": operator_name,
                "note": note,
                "success": bool(push_result.get("success")),
                "message_status": work_order.message_status.value,
                "message_error": work_order.message_error,
                "message_id": work_order.message_id,
                "trigger": trigger,
            },
        )
        return push_result

    def _append_timeline_event(self, work_order: WorkOrder, event_type: str, **payload) -> None:
        entry = {
            "type": event_type,
            "at": datetime.now().isoformat(),
        }
        for key, value in payload.items():
            if value not in ("", None, []):
                entry[key] = value
        work_order.timeline = list(work_order.timeline or [])
        work_order.timeline.append(entry)

    def _normalize_date_field(self, value: str | None) -> str:
        normalized = str(value or "").strip()
        return normalized if normalized in self.SUPPORTED_DATE_FIELDS else "activity"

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

    def _get_timeout_due_at(self, work_order: WorkOrder):
        timeout_minutes = self.TIMEOUT_MINUTES_BY_STATUS.get(work_order.status)
        if not timeout_minutes:
            return None
        anchor_time = work_order.updated_at or work_order.created_at
        if not anchor_time:
            return None
        return anchor_time + timedelta(minutes=timeout_minutes)

    def _is_overdue(self, work_order: WorkOrder, *, timeout_due_at_dt=None) -> bool:
        due_at = timeout_due_at_dt if timeout_due_at_dt is not None else self._get_timeout_due_at(work_order)
        return bool(due_at and datetime.now() >= due_at)

    def _is_auto_reminder_enabled(self) -> bool:
        if self.config is None:
            return True
        return bool(getattr(self.config, "work_order_auto_reminder_enabled", True))

    def _parse_quiet_hours_time(self, value: str):
        normalized = str(value or "").strip()
        if not normalized:
            return None
        try:
            return datetime.strptime(normalized, "%H:%M").time()
        except ValueError:
            return None

    def _is_within_auto_reminder_quiet_hours(self, *, now=None) -> bool:
        if self.config is None:
            return False

        start_time = self._parse_quiet_hours_time(getattr(self.config, "work_order_auto_reminder_quiet_hours_start", ""))
        end_time = self._parse_quiet_hours_time(getattr(self.config, "work_order_auto_reminder_quiet_hours_end", ""))
        if start_time is None or end_time is None or start_time == end_time:
            return False

        current_time = (now or datetime.now()).time().replace(second=0, microsecond=0)
        if start_time < end_time:
            return start_time <= current_time < end_time
        return current_time >= start_time or current_time < end_time

    def _should_run_auto_reminder(self, work_order: WorkOrder) -> bool:
        if not self._is_auto_reminder_enabled():
            return False
        if self._is_within_auto_reminder_quiet_hours():
            return False
        if work_order.status not in self.TIMEOUT_MINUTES_BY_STATUS:
            return False
        if not self._is_overdue(work_order):
            return False
        if self._get_auto_reminder_blocker(work_order):
            return False
        return True

    def _get_auto_reminder_blocker(self, work_order: WorkOrder) -> str:
        if not str(work_order.assignee_id or "").strip():
            return "missing_assignee"
        if self.wechat_push_service:
            return self.wechat_push_service.get_work_order_notification_blocker(work_order)
        if not str(work_order.wechat_openid or "").strip():
            return "missing_openid"
        return "wechat_service_unavailable"

    def _touch(self, work_order: WorkOrder) -> None:
        work_order.updated_at = datetime.now()

    def _set_latest_note(self, work_order: WorkOrder, note: str) -> None:
        cleaned_note = str(note or "").strip()
        if cleaned_note:
            work_order.notes = cleaned_note

    def _record_work_order_audit(
        self,
        work_order: WorkOrder,
        *,
        request=None,
        action: str,
        result: str = "success",
        details: dict | None = None,
    ) -> None:
        if self.config is None:
            return

        payload = {
            "alarm_id": work_order.alarm_id,
            "elevator_id": work_order.elevator_id,
            "elevator_name": work_order.elevator_name,
            "work_order_type": work_order.work_order_type,
            "status": work_order.status.value,
            "assignee_name": work_order.assignee_name,
            "message_status": work_order.message_status.value,
            "message_error": work_order.message_error,
            "message_id": work_order.message_id,
        }
        payload.update(self._compact_audit_details(details or {}))

        append_audit_event(
            self.config,
            request=request,
            action=action,
            result=result,
            resource_type="work_order",
            resource_id=work_order.id,
            resource_name=work_order.elevator_name or work_order.id,
            details=self._compact_audit_details(payload),
        )

    def _compact_audit_details(self, payload: dict) -> dict:
        compact = {}
        for key, value in payload.items():
            if value in ("", None, []):
                continue
            compact[key] = value.value if hasattr(value, "value") else value
        return compact

    def _require_work_order(self, work_order_id: str) -> WorkOrder:
        work_order = self.get_work_order(work_order_id)
        if work_order is None:
            raise LookupError("work_order_not_found")
        return work_order



