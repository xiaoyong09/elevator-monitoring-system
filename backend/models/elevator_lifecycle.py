"""Elevator lifecycle domain models."""

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from enum import Enum
from typing import List, Optional


class ElevatorLifecycleStage(str, Enum):
    """Business stages for the elevator asset lifecycle."""

    ONBOARDING = "onboarding"
    CALIBRATION = "calibration"
    OPERATION = "operation"
    MAINTENANCE = "maintenance"
    INSPECTION = "inspection"
    INCIDENT = "incident"
    SUSPENDED = "suspended"
    RETIRED = "retired"


class ElevatorLifecycleStatus(str, Enum):
    """State of a lifecycle event."""

    PLANNED = "planned"
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass
class ElevatorLifecycleEvent:
    """A maintainable event in an elevator's whole-life record."""

    id: str
    elevator_id: str
    stage: ElevatorLifecycleStage
    title: str
    status: ElevatorLifecycleStatus = ElevatorLifecycleStatus.PENDING
    occurred_at: Optional[datetime] = None
    due_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    responsible_party: str = ""
    vendor: str = ""
    certificate_no: str = ""
    notes: str = ""
    attachments: List[str] = field(default_factory=list)
    is_deleted: bool = False
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["stage"] = self.stage.value
        data["status"] = self.status.value
        for key in ("occurred_at", "due_at", "completed_at", "created_at", "updated_at"):
            value = data.get(key)
            data[key] = value.isoformat() if hasattr(value, "isoformat") else value
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "ElevatorLifecycleEvent":
        parsed = dict(data)
        if "stage" in parsed and not isinstance(parsed["stage"], ElevatorLifecycleStage):
            parsed["stage"] = ElevatorLifecycleStage(parsed["stage"])
        if "status" in parsed and not isinstance(parsed["status"], ElevatorLifecycleStatus):
            parsed["status"] = ElevatorLifecycleStatus(parsed["status"])
        for key in ("occurred_at", "due_at", "completed_at", "created_at", "updated_at"):
            if parsed.get(key) and isinstance(parsed[key], str):
                parsed[key] = datetime.fromisoformat(parsed[key])
        parsed["is_deleted"] = bool(parsed.get("is_deleted", False))
        parsed["attachments"] = list(parsed.get("attachments") or [])
        names = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in parsed.items() if key in names})
