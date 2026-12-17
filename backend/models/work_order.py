from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from enum import Enum
from typing import Optional


class WorkOrderStatus(str, Enum):
    PENDING = "pending"
    NOTIFIED = "notified"
    HANDLING = "handling"
    RESOLVED = "resolved"
    CLOSED = "closed"
    BLOCKED = "blocked"


class WorkOrderMessageStatus(str, Enum):
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"


def normalize_work_order_status(value) -> WorkOrderStatus:
    if isinstance(value, WorkOrderStatus):
        return value
    normalized = str(value or "").strip().lower()
    if normalized == "open":
        return WorkOrderStatus.PENDING
    if normalized == "acknowledged":
        return WorkOrderStatus.HANDLING
    try:
        return WorkOrderStatus(normalized or WorkOrderStatus.PENDING.value)
    except ValueError:
        return WorkOrderStatus.PENDING


@dataclass
class WorkOrder:
    id: str
    alarm_id: str
    elevator_id: str
    elevator_name: str
    work_order_type: str
    status: WorkOrderStatus = WorkOrderStatus.PENDING
    assignee_id: str = ""
    assignee_name: str = ""
    wechat_openid: str = ""
    message_status: WorkOrderMessageStatus = WorkOrderMessageStatus.PENDING
    message_error: str = ""
    message_id: str = ""
    snapshot_path: str = ""
    notes: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    resolved_at: Optional[datetime] = None
    last_reminded_at: Optional[datetime] = None
    reminder_count: int = 0
    timeline: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["status"] = self.status.value
        data["message_status"] = self.message_status.value
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        data["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        data["resolved_at"] = self.resolved_at.isoformat() if self.resolved_at else None
        data["last_reminded_at"] = self.last_reminded_at.isoformat() if self.last_reminded_at else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "WorkOrder":
        parsed = dict(data)
        if "status" in parsed and not isinstance(parsed["status"], WorkOrderStatus):
            parsed["status"] = normalize_work_order_status(parsed["status"])
        if "message_status" in parsed and not isinstance(parsed["message_status"], WorkOrderMessageStatus):
            parsed["message_status"] = WorkOrderMessageStatus(parsed["message_status"])
        if "created_at" in parsed and isinstance(parsed["created_at"], str):
            parsed["created_at"] = datetime.fromisoformat(parsed["created_at"])
        if "updated_at" in parsed and isinstance(parsed["updated_at"], str):
            parsed["updated_at"] = datetime.fromisoformat(parsed["updated_at"])
        if "resolved_at" in parsed and isinstance(parsed["resolved_at"], str):
            parsed["resolved_at"] = datetime.fromisoformat(parsed["resolved_at"])
        if "last_reminded_at" in parsed and isinstance(parsed["last_reminded_at"], str):
            parsed["last_reminded_at"] = datetime.fromisoformat(parsed["last_reminded_at"])
        if "timeline_json" in parsed and "timeline" not in parsed:
            parsed["timeline"] = parsed.pop("timeline_json")
        parsed["timeline"] = list(parsed.get("timeline") or [])
        parsed["reminder_count"] = int(parsed.get("reminder_count") or 0)
        names = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in parsed.items() if key in names})


