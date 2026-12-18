"""
系统配置模型
"""

from dataclasses import dataclass, field, fields, asdict
from typing import Dict, Any, Optional
from datetime import datetime
import json


@dataclass
class SystemConfig:
    """系统配置"""

    # 服务器配置
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False

    # 数据库配置
    db_path: str = "./data/elevator.db"

    # 视频流配置
    stream_buffer_size: int = 1
    stream_timeout: int = 30
    live_preview_enabled: bool = True
    live_preview_target_fps: int = 45
    live_preview_max_width: int = 1280
    live_preview_quality: int = 70
    live_preview_idle_timeout_seconds: int = 15

    # 报警配置
    enable_voice: bool = True
    enable_push: bool = True
    alarm_cooldown: int = 120  # 报警冷却时间（秒）
    work_order_auto_reminder_enabled: bool = True
    work_order_auto_reminder_interval_seconds: int = 60
    work_order_auto_reminder_quiet_hours_start: str = ""
    work_order_auto_reminder_quiet_hours_end: str = ""

    # 语音配置
    tts_enabled: bool = False
    tts_engine: str = "pyttsx3"  # gtts, pyttsx3, edge-tts
    voice_volume: float = 0.8
    tts_provider: str = "local"  # local, custom_http
    custom_tts_provider: str = "custom_http"
    custom_tts_endpoint: str = ""
    custom_tts_api_key: str = ""
    custom_tts_voice_id: str = ""
    custom_tts_format: str = "wav"
    custom_tts_speed: float = 1.0
    voice_preset_messages: Dict[str, str] = field(default_factory=dict)

    # 推送配置
    push_webhook: str = ""
    push_enabled: bool = False
    wechat_enabled: bool = False
    wechat_app_id: str = ""
    wechat_app_secret: str = ""
    wechat_template_id_trap: str = ""
    wechat_template_id_door_block: str = ""
    wechat_validation_status: str = "never"
    wechat_validation_error: str = ""
    wechat_validated_at: str = ""

    # 日志配置
    log_level: str = "INFO"
    log_path: str = "./logs"
    log_max_size: int = 100  # MB

    # 前端配置
    frontend_port: int = 3000
    cors_origins: str = ""

    # 最小认证配置
    auth_enabled: bool = False
    operator_token: str = ""

    # 默认时间阈值
    default_suspect_threshold: int = 90
    default_tip_time: int = 20
    default_door_block_time: int = 60
    default_door_stable_time: int = 3

    # 默认检测阈值
    default_door_variance: float = 500.0
    default_flow_threshold: float = 0.5
    default_consecutive_frames: int = 5

    # Person model required for video-only trapped-person prewarnings.
    ai_vision_enabled: bool = False
    ai_vision_backend: str = "opencv_dnn_onnx"
    ai_vision_model_path: str = ""
    ai_vision_input_size: int = 640
    ai_vision_confidence_threshold: float = 0.35
    ai_vision_nms_threshold: float = 0.45
    ai_vision_min_interval_seconds: float = 1.0
    ai_vision_trigger_mode: str = "always"
    ai_vision_person_confirm_threshold: float = 0.55
    ai_vision_dnn_engine: str = "auto"
    ai_vision_runtime: str = "auto"
    ai_vision_pool_size: int = 0

    # 元数据
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def __post_init__(self):
        # Migrate legacy candidate-only sampling to periodic person detection.
        self.ai_vision_trigger_mode = "always"
        runtime = str(self.ai_vision_runtime or "auto").strip().lower()
        self.ai_vision_runtime = runtime if runtime in {"auto", "opencv", "directml", "cuda", "openvino", "cpu"} else "auto"
        try:
            pool_size = int(self.ai_vision_pool_size or 0)
        except (TypeError, ValueError):
            pool_size = 0
        self.ai_vision_pool_size = max(0, min(16, pool_size))

    def to_dict(self) -> dict:
        """转换为字典"""
        data = asdict(self)
        data['created_at'] = self.created_at.isoformat() if self.created_at else None
        data['updated_at'] = self.updated_at.isoformat() if self.updated_at else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> 'SystemConfig':
        """从字典创建"""
        data = {
            key: value
            for key, value in (data or {}).items()
            if key in {item.name for item in fields(cls)}
        }
        if 'created_at' in data and isinstance(data['created_at'], str):
            data['created_at'] = datetime.fromisoformat(data['created_at'])
        if 'updated_at' in data and isinstance(data['updated_at'], str):
            data['updated_at'] = datetime.fromisoformat(data['updated_at'])
        return cls(**data)

    def to_json(self) -> str:
        """序列化为JSON"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, json_str: str) -> 'SystemConfig':
        """从JSON解析"""
        return cls.from_dict(json.loads(json_str))

    def save(self, filepath: str):
        """保存到文件"""
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(self.to_json())

    @classmethod
    def load(cls, filepath: str) -> 'SystemConfig':
        """从文件加载"""
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                return cls.from_json(f.read())
        except FileNotFoundError:
            return cls()
