import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.models.config import SystemConfig  # noqa: E402
from backend.main import build_cors_origins  # noqa: E402


def test_system_config_defaults_to_local_tts_engine_for_windows_deployments():
    config = SystemConfig()

    assert config.tts_engine == "pyttsx3"


def test_system_config_defaults_match_field_voice_pilot_thresholds():
    config = SystemConfig()

    assert config.default_suspect_threshold == 90
    assert config.default_tip_time == 20
    assert config.default_door_block_time == 60
    assert config.default_flow_threshold == 0.5


def test_system_config_defaults_keep_ai_vision_review_disabled_until_model_is_configured():
    config = SystemConfig()

    assert config.ai_vision_enabled is False
    assert config.ai_vision_backend == "opencv_dnn_onnx"
    assert config.ai_vision_model_path == ""
    assert config.ai_vision_input_size == 640
    assert config.ai_vision_min_interval_seconds == 1.0
    assert config.ai_vision_trigger_mode == "always"
    assert config.ai_vision_dnn_engine == "auto"
    assert config.ai_vision_runtime == "auto"
    assert config.ai_vision_pool_size == 0
    assert not hasattr(config, "ai_vision_object_confirm_threshold")


def test_system_config_ignores_removed_object_recognition_threshold_from_older_files():
    config = SystemConfig.from_dict({
        "ai_vision_object_confirm_threshold": 0.5,
        "ai_vision_enabled": True,
    })

    assert config.ai_vision_enabled is True
    assert not hasattr(config, "ai_vision_object_confirm_threshold")


def test_system_config_defaults_enable_high_fps_live_preview_channel():
    config = SystemConfig()

    assert config.live_preview_enabled is True
    assert config.live_preview_target_fps == 45
    assert config.live_preview_max_width == 1280
    assert config.live_preview_quality == 70
    assert config.live_preview_idle_timeout_seconds == 15


def test_system_config_dataclass_keeps_development_open_write_default():
    config = SystemConfig()

    assert config.auth_enabled is False
    assert config.operator_token == ""


def test_default_cors_origins_exclude_wildcard_with_credentials():
    origins = build_cors_origins(SystemConfig())

    assert "*" not in origins
    assert "http://localhost:3000" in origins
    assert "http://127.0.0.1:3000" in origins


def test_system_config_cors_origins_are_used_for_allowlist():
    config = SystemConfig.from_dict({
        "cors_origins": "https://field-console.example, *, http://192.168.1.50:3000",
    })

    origins = build_cors_origins(config)

    assert "https://field-console.example" in origins
    assert "http://192.168.1.50:3000" in origins
    assert "*" not in origins


def test_repository_config_template_does_not_embed_test_runtime_state():
    # Live system.json is ignored and may contain a valid field password.
    # Verify the public template instead of inspecting deployment credentials.
    config_path = ROOT / "config" / "system.example.json"
    payload = json.loads(config_path.read_text(encoding="utf-8"))

    assert payload["db_path"] == "./data/elevator.db"
    assert payload["wechat_enabled"] is False
    assert payload["wechat_app_id"] == ""
    assert payload["wechat_app_secret"] == ""
    assert payload["wechat_template_id_trap"] == ""
    assert payload["wechat_template_id_door_block"] == ""
    assert payload["wechat_validation_status"] == "never"
    assert payload["wechat_validation_error"] == ""
    assert payload["wechat_validated_at"] == ""
    assert payload["cors_origins"] == ""
    assert payload["auth_enabled"] is True
    assert payload["operator_token"] == ""
    assert payload["work_order_auto_reminder_enabled"] is True
    assert payload["work_order_auto_reminder_interval_seconds"] == 60
    assert payload["work_order_auto_reminder_quiet_hours_start"] == ""
    assert payload["work_order_auto_reminder_quiet_hours_end"] == ""
    assert payload["default_suspect_threshold"] == 90
    assert payload["default_tip_time"] == 20
    assert payload["default_door_block_time"] == 60
    assert payload["default_flow_threshold"] == 0.5
    assert payload["live_preview_enabled"] is True
    assert payload["live_preview_target_fps"] == 45
    assert payload["live_preview_max_width"] == 1280
    assert payload["live_preview_quality"] == 70
    assert payload["live_preview_idle_timeout_seconds"] == 15
    assert payload["ai_vision_enabled"] is False
    assert payload["ai_vision_model_path"] == ""
    assert payload["ai_vision_trigger_mode"] == "always"
    assert payload["ai_vision_dnn_engine"] == "auto"
