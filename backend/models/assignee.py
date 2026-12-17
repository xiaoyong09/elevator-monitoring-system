from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from typing import Optional


@dataclass
class Assignee:
    id: str
    name: str
    phone: str = ""
    wechat_openid: str = ""
    is_active: bool = True
    notes: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["created_at"] = self.created_at.isoformat() if self.created_at else None
        data["updated_at"] = self.updated_at.isoformat() if self.updated_at else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Assignee":
        parsed = dict(data)
        if "created_at" in parsed and isinstance(parsed["created_at"], str):
            parsed["created_at"] = datetime.fromisoformat(parsed["created_at"])
        if "updated_at" in parsed and isinstance(parsed["updated_at"], str):
            parsed["updated_at"] = datetime.fromisoformat(parsed["updated_at"])
        if "is_active" in parsed:
            parsed["is_active"] = bool(parsed["is_active"])
        names = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in parsed.items() if key in names})
