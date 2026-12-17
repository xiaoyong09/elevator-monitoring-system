"""
报警记录模型
"""

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from enum import Enum
import json
from typing import Any, Dict, List, Optional


class AlarmType(str, Enum):
    """报警类型"""

    TRAP = "trap"
    DOOR_BLOCK = "door_block"
    DOOR_CYCLE = "door_cycle"
    EBIKE = "ebike"
    OFFLINE = "offline"
    TEMPERATURE = "temperature"
    SPEED = "speed"
    OTHER = "other"


class AlarmLevel(str, Enum):
    """报警级别"""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"
    EMERGENCY = "emergency"


class AlarmStatus(str, Enum):
    """报警状态"""

    PENDING = "pending"
    HANDLING = "handling"
    RESOLVED = "resolved"
    CLOSED = "closed"


@dataclass
class Alarm:
    """报警记录"""

    id: str
    elevator_id: str
    elevator_name: str
    alarm_type: AlarmType
    occurred_at: datetime = field(default_factory=datetime.now)
    resolved_at: Optional[datetime] = None
    duration_seconds: int = 0
    level: AlarmLevel = AlarmLevel.WARNING
    status: AlarmStatus = AlarmStatus.PENDING
    description: str = ""
    location: str = ""
    handler: str = ""
    handler_phone: str = ""
    handle_note: str = ""
    extra_data: Dict[str, Any] = field(default_factory=dict)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    images: List[str] = field(default_factory=list)
    audio_url: str = ""

    def to_dict(self) -> dict:
        data = asdict(self)
        data["alarm_type"] = self.alarm_type.value
        data["level"] = self.level.value
        data["status"] = self.status.value
        data["occurred_at"] = self.occurred_at.isoformat() if self.occurred_at else None
        data["resolved_at"] = self.resolved_at.isoformat() if self.resolved_at else None
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        data["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Alarm":
        parsed = dict(data)
        if "alarm_type" in parsed and not isinstance(parsed["alarm_type"], AlarmType):
            if parsed["alarm_type"] == "cabin_object":
                parsed["alarm_type"] = AlarmType.OTHER
            else:
                parsed["alarm_type"] = AlarmType(parsed["alarm_type"])
        if "level" in parsed and not isinstance(parsed["level"], AlarmLevel):
            parsed["level"] = AlarmLevel(parsed["level"])
        if "status" in parsed and not isinstance(parsed["status"], AlarmStatus):
            parsed["status"] = AlarmStatus(parsed["status"])
        if "occurred_at" in parsed and isinstance(parsed["occurred_at"], str):
            parsed["occurred_at"] = datetime.fromisoformat(parsed["occurred_at"])
        if "resolved_at" in parsed and isinstance(parsed["resolved_at"], str):
            parsed["resolved_at"] = datetime.fromisoformat(parsed["resolved_at"])
        if "created_at" in parsed and isinstance(parsed["created_at"], str):
            parsed["created_at"] = datetime.fromisoformat(parsed["created_at"])
        if "updated_at" in parsed and isinstance(parsed["updated_at"], str):
            parsed["updated_at"] = datetime.fromisoformat(parsed["updated_at"])
        names = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in parsed.items() if key in names})

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "Alarm":
        return cls.from_dict(json.loads(json_str))

    def resolve(self):
        self.status = AlarmStatus.RESOLVED
        self.resolved_at = datetime.now()
        self.duration_seconds = int((self.resolved_at - self.occurred_at).total_seconds())
        self.updated_at = datetime.now()

    def close(self):
        self.status = AlarmStatus.CLOSED
        self.updated_at = datetime.now()

    def start_handle(self, handler: str = "", note: str = ""):
        self.status = AlarmStatus.HANDLING
        if handler:
            self.handler = handler
        if note:
            self.handle_note = note
        self.updated_at = datetime.now()

    def update_note(self, note: str):
        self.handle_note = note
        self.updated_at = datetime.now()

    def get_display_level(self) -> str:
        level_map = {
            AlarmLevel.INFO: "信息",
            AlarmLevel.WARNING: "警告",
            AlarmLevel.CRITICAL: "严重",
            AlarmLevel.EMERGENCY: "紧急",
        }
        return level_map.get(self.level, "未知")

    def get_display_type(self) -> str:
        type_map = {
            AlarmType.TRAP: "困人报警",
            AlarmType.DOOR_BLOCK: "挡门报警",
            AlarmType.DOOR_CYCLE: "反复开关门",
            AlarmType.EBIKE: "电动车入梯",
            AlarmType.OFFLINE: "设备离线",
            AlarmType.TEMPERATURE: "温度异常",
            AlarmType.SPEED: "速度异常",
            AlarmType.OTHER: "其他报警",
        }
        return type_map.get(self.alarm_type, "未知")

    def get_display_status(self) -> str:
        status_map = {
            AlarmStatus.PENDING: "待处理",
            AlarmStatus.HANDLING: "处理中",
            AlarmStatus.RESOLVED: "已解决",
            AlarmStatus.CLOSED: "已关闭",
        }
        return status_map.get(self.status, "未知")


def create_trap_alarm(elevator) -> Alarm:
    """创建困人报警"""

    return Alarm(
        id=f"trap_{elevator.id}_{int(datetime.now().timestamp())}",
        elevator_id=elevator.id,
        elevator_name=elevator.name,
        alarm_type=AlarmType.TRAP,
        level=AlarmLevel.EMERGENCY,
        status=AlarmStatus.PENDING,
        description=f"电梯 {elevator.name} 检测到疑似困人情况",
        location=elevator.location or elevator.get_display_name(),
    )


def create_door_block_alarm(elevator) -> Alarm:
    """创建挡门报警"""

    return Alarm(
        id=f"door_{elevator.id}_{int(datetime.now().timestamp())}",
        elevator_id=elevator.id,
        elevator_name=elevator.name,
        alarm_type=AlarmType.DOOR_BLOCK,
        level=AlarmLevel.WARNING,
        status=AlarmStatus.PENDING,
        description=f"电梯 {elevator.name} 门长时间未关闭",
        location=elevator.location or elevator.get_display_name(),
    )


def create_door_cycle_alarm(elevator, cycle_count: Optional[int] = None) -> Alarm:
    """Create an alarm for repeated door open/close cycles."""

    extra_data: Dict[str, Any] = {}
    if cycle_count is not None:
        extra_data["cycle_count"] = int(cycle_count)

    return Alarm(
        id=f"door_cycle_{elevator.id}_{int(datetime.now().timestamp())}",
        elevator_id=elevator.id,
        elevator_name=elevator.name,
        alarm_type=AlarmType.DOOR_CYCLE,
        level=AlarmLevel.WARNING,
        status=AlarmStatus.PENDING,
        description=f"Elevator {elevator.name} door repeatedly opened and closed",
        location=elevator.location or elevator.get_display_name(),
        extra_data=extra_data,
    )
