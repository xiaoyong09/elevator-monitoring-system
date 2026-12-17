"""
Elevator domain models.
"""

from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from enum import Enum
import json
from typing import Any, Dict, List, Optional

from ..utils.elevator_directory import normalize_building_label


class ElevatorStateEnum(str, Enum):
    """Elevator runtime state."""

    ONLINE = "online"
    OFFLINE = "offline"
    RUNNING = "running"
    IDLE = "idle"
    SUSPECT = "suspect"
    ALARM = "alarm"
    DOOR_OPEN = "door_open"
    MAINTENANCE = "maintenance"


class ElevatorModel(str, Enum):
    """Elevator category."""

    PASSENGER = "passenger"
    CARGO = "cargo"
    HOME = "home"
    ESCALATOR = "escalator"


def _filter_dataclass_fields(cls, data: Optional[dict]) -> dict:
    """Keep only declared dataclass field names when deserializing stored JSON."""
    names = {item.name for item in fields(cls)}
    return {key: value for key, value in (data or {}).items() if key in names}


@dataclass
class ROIPosition:
    """ROI geometry."""

    x: int
    y: int
    width: int
    height: int
    type: str = "door"
    name: str = ""
    frame_width: Optional[int] = None
    frame_height: Optional[int] = None

    @classmethod
    def from_dict(cls, data: Any) -> "ROIPosition":
        if isinstance(data, cls):
            return cls(**asdict(data))
        return cls(**_filter_dataclass_fields(cls, data))


@dataclass
class ElevatorConfig:
    """Detection configuration."""

    suspect_threshold: int = 90
    tip_notification_time: int = 20
    door_block_time: int = 60
    door_stable_time: int = 3
    door_variance_threshold: float = 500.0
    flow_threshold: float = 0.5
    consecutive_frames: int = 5
    floor_display_stable_stop_seconds: float = 2.0
    door_cycle_window_seconds: int = 120
    door_cycle_count_threshold: int = 3
    door_cycle_cooldown: int = 120
    motion_region_min_active_count: int = 1
    evidence_short_window_seconds: float = 3.0
    evidence_review_window_seconds: float = 8.0
    ai_result_max_age_seconds: float = 3.0

    def to_dict(self) -> dict:
        return {**getattr(self, '_legacy_fields', {}), **asdict(self)}

    @classmethod
    def from_dict(cls, data: dict) -> "ElevatorConfig":
        # Historical device/calibration JSON may contain fields from another
        # release. Preserve them for round trips without passing them to __init__.
        names = {item.name for item in fields(cls)}
        result = cls(**{key: value for key, value in data.items() if key in names})
        result._legacy_fields = {key: value for key, value in data.items() if key not in names}
        return result


@dataclass
class ElevatorCalibration:
    """Calibration snapshot plus door-baseline verification state."""

    mode: str = "auto"
    completed_at: Optional[datetime] = None
    sample_count: int = 0
    sample_target: int = 30
    duration_seconds: float = 10.0
    config: ElevatorConfig = field(default_factory=ElevatorConfig)
    previous_config: Optional[ElevatorConfig] = None
    door_baseline_required: bool = False
    door_baseline_status: str = "verified"
    door_baseline_verified_at: Optional[datetime] = None
    door_baseline_note: str = ""
    door_baseline_pending_items: List[str] = field(default_factory=list)
    door_baseline_reference_config: Optional[ElevatorConfig] = None
    door_baseline_reference_roi: Optional[ROIPosition] = None

    def to_dict(self) -> dict:
        data = asdict(self)
        data["completed_at"] = self.completed_at.isoformat() if self.completed_at else None
        data["config"] = self.config.to_dict() if self.config else None
        data["previous_config"] = (
            self.previous_config.to_dict() if self.previous_config else None
        )
        data["door_baseline_verified_at"] = (
            self.door_baseline_verified_at.isoformat()
            if self.door_baseline_verified_at
            else None
        )
        data["door_baseline_reference_config"] = (
            self.door_baseline_reference_config.to_dict()
            if self.door_baseline_reference_config
            else None
        )
        data["door_baseline_reference_roi"] = (
            asdict(self.door_baseline_reference_roi)
            if self.door_baseline_reference_roi
            else None
        )
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "ElevatorCalibration":
        parsed = dict(data)
        if parsed.get("completed_at") and isinstance(parsed["completed_at"], str):
            parsed["completed_at"] = datetime.fromisoformat(parsed["completed_at"])
        if parsed.get("config") and isinstance(parsed["config"], dict):
            parsed["config"] = ElevatorConfig.from_dict(parsed["config"])
        if parsed.get("previous_config") and isinstance(parsed["previous_config"], dict):
            parsed["previous_config"] = ElevatorConfig.from_dict(parsed["previous_config"])
        if parsed.get("door_baseline_verified_at") and isinstance(
            parsed["door_baseline_verified_at"], str
        ):
            parsed["door_baseline_verified_at"] = datetime.fromisoformat(
                parsed["door_baseline_verified_at"]
            )
        if parsed.get("door_baseline_reference_config") and isinstance(
            parsed["door_baseline_reference_config"], dict
        ):
            parsed["door_baseline_reference_config"] = ElevatorConfig.from_dict(
                parsed["door_baseline_reference_config"]
            )
        if parsed.get("door_baseline_reference_roi") and isinstance(
            parsed["door_baseline_reference_roi"], dict
        ):
            parsed["door_baseline_reference_roi"] = ROIPosition.from_dict(
                parsed["door_baseline_reference_roi"]
            )
        return cls(**_filter_dataclass_fields(cls, parsed))

    def ensure_door_baseline_reference(
        self,
        *,
        config: Optional[ElevatorConfig] = None,
        door_roi: Optional[ROIPosition] = None,
    ):
        if self.door_baseline_reference_config is None and config is not None:
            self.door_baseline_reference_config = ElevatorConfig.from_dict(config.to_dict())
        if self.door_baseline_reference_roi is None and door_roi is not None:
            self.door_baseline_reference_roi = ROIPosition(**asdict(door_roi))

    def confirm_door_baseline(
        self,
        *,
        config: Optional[ElevatorConfig] = None,
        door_roi: Optional[ROIPosition] = None,
        note: str = "",
        verified_at: Optional[datetime] = None,
    ):
        self.door_baseline_required = False
        self.door_baseline_status = "verified"
        self.door_baseline_verified_at = verified_at or datetime.now()
        self.door_baseline_note = note
        self.door_baseline_pending_items = []
        self.door_baseline_reference_config = (
            ElevatorConfig.from_dict(config.to_dict()) if config else None
        )
        self.door_baseline_reference_roi = (
            ROIPosition(**asdict(door_roi)) if door_roi else None
        )

    def mark_door_baseline_pending(self, pending_items: List[str]):
        self.door_baseline_pending_items = list(dict.fromkeys(pending_items or []))
        self.door_baseline_required = bool(self.door_baseline_pending_items)
        self.door_baseline_status = "pending" if self.door_baseline_required else "verified"


@dataclass
class RecognitionProfile:
    """Per-elevator, review-driven recognition tuning record."""

    version: int = 1
    updated_at: Optional[datetime] = None
    sample_count: int = 0
    quality: Dict[str, Any] = field(default_factory=dict)
    recommended_config: Optional[ElevatorConfig] = None
    previous_config: Optional[ElevatorConfig] = None
    status: str = "idle"
    reason: str = ""
    history: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "sample_count": self.sample_count,
            "quality": self.quality,
            "recommended_config": self.recommended_config.to_dict() if self.recommended_config else None,
            "previous_config": self.previous_config.to_dict() if self.previous_config else None,
            "status": self.status,
            "reason": self.reason,
            "history": self.history,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RecognitionProfile":
        parsed = dict(data)
        if isinstance(parsed.get("updated_at"), str):
            parsed["updated_at"] = datetime.fromisoformat(parsed["updated_at"])
        for key in ("recommended_config", "previous_config"):
            if isinstance(parsed.get(key), dict):
                parsed[key] = ElevatorConfig.from_dict(parsed[key])
        return cls(**_filter_dataclass_fields(cls, parsed))


@dataclass
class Elevator:
    """Elevator aggregate."""

    id: str
    name: str
    location: str = ""
    building: str = ""
    floor: str = ""
    model: ElevatorModel = ElevatorModel.PASSENGER
    camera_ip: str = ""
    camera_port: int = 554
    camera_vendor: str = ""
    camera_model: str = ""
    rtsp_url: str = ""
    has_audio: bool = True
    assignee_id: str = ""
    state: ElevatorStateEnum = ElevatorStateEnum.OFFLINE
    state_updated_at: Optional[datetime] = None
    config: ElevatorConfig = field(default_factory=ElevatorConfig)
    last_calibration: Optional[ElevatorCalibration] = None
    recognition_profile: Optional[RecognitionProfile] = None
    rois: List[ROIPosition] = field(default_factory=list)
    trap_timer: int = 0
    door_timer: int = 0
    last_frame_time: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    is_active: bool = True

    def __post_init__(self):
        self.normalize_directory_fields()

    def normalize_directory_fields(self):
        self.building = normalize_building_label(self.building)

    def to_dict(self) -> dict:
        self.normalize_directory_fields()
        data = asdict(self)
        data["state"] = self.state.value
        data["model"] = self.model.value
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        data["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        data["state_updated_at"] = (
            self.state_updated_at.isoformat() if self.state_updated_at else None
        )
        data["config"] = self.config.to_dict()
        data["last_calibration"] = (
            self.last_calibration.to_dict() if self.last_calibration else None
        )
        data["recognition_profile"] = (
            self.recognition_profile.to_dict() if self.recognition_profile else None
        )
        data["last_frame_time"] = (
            self.last_frame_time.isoformat() if self.last_frame_time else None
        )
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Elevator":
        parsed = dict(data)
        if "config" in parsed:
            if isinstance(parsed["config"], dict):
                parsed["config"] = ElevatorConfig.from_dict(parsed["config"])
            elif parsed["config"] is None:
                parsed.pop("config")
        if "last_calibration" in parsed and isinstance(parsed["last_calibration"], dict):
            parsed["last_calibration"] = ElevatorCalibration.from_dict(parsed["last_calibration"])
        if "recognition_profile" in parsed and isinstance(parsed["recognition_profile"], dict):
            parsed["recognition_profile"] = RecognitionProfile.from_dict(parsed["recognition_profile"])
        if "state" in parsed and not isinstance(parsed["state"], ElevatorStateEnum):
            parsed["state"] = ElevatorStateEnum(parsed["state"])
        if "model" in parsed and not isinstance(parsed["model"], ElevatorModel):
            parsed["model"] = ElevatorModel(parsed["model"])
        if "created_at" in parsed and isinstance(parsed["created_at"], str):
            parsed["created_at"] = datetime.fromisoformat(parsed["created_at"])
        if "updated_at" in parsed and isinstance(parsed["updated_at"], str):
            parsed["updated_at"] = datetime.fromisoformat(parsed["updated_at"])
        if "state_updated_at" in parsed and isinstance(parsed["state_updated_at"], str):
            parsed["state_updated_at"] = datetime.fromisoformat(parsed["state_updated_at"])
        if "last_frame_time" in parsed and isinstance(parsed["last_frame_time"], str):
            parsed["last_frame_time"] = datetime.fromisoformat(parsed["last_frame_time"])
        if "rois" in parsed:
            parsed["rois"] = [
                ROIPosition.from_dict(roi) if isinstance(roi, dict) else roi
                for roi in (parsed["rois"] or [])
            ]
        return cls(**_filter_dataclass_fields(cls, parsed))

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, json_str: str) -> "Elevator":
        return cls.from_dict(json.loads(json_str))

    def update_state(self, new_state: ElevatorStateEnum):
        self.state = new_state
        self.state_updated_at = datetime.now()
        self.updated_at = datetime.now()

    def get_roi(self, roi_type: str) -> Optional[ROIPosition]:
        for roi in self.rois:
            if roi.type == roi_type:
                return roi
        return None

    def add_roi(self, roi: ROIPosition):
        self.rois = [item for item in self.rois if item.type != roi.type]
        self.rois.append(roi)
        self.updated_at = datetime.now()

    def remove_roi(self, roi_type: str):
        self.rois = [item for item in self.rois if item.type != roi_type]
        self.updated_at = datetime.now()

    def get_display_name(self) -> str:
        parts = []
        if self.building:
            parts.append(self.building)
        if self.floor:
            parts.append(self.floor)
        if self.name:
            parts.append(self.name)
        return "-".join(parts) if parts else self.name

    def is_online(self) -> bool:
        return self.state != ElevatorStateEnum.OFFLINE

    def is_alarming(self) -> bool:
        return self.state == ElevatorStateEnum.ALARM
