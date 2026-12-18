import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402


def install_config(config: SystemConfig) -> TestClient:
    main_module.system_config = config
    set_config(config)
    return TestClient(main_module.app)


def restore_config(previous):
    main_module.system_config = previous
    set_config(previous)


def test_ai_vision_preflight_reports_default_disabled_runtime():
    previous = main_module.system_config
    client = install_config(SystemConfig(ai_vision_enabled=False))

    try:
        response = client.get("/api/config/ai-vision/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert payload["enabled"] is False
        assert payload["ready"] is False
        assert payload["status"] == "disabled"
        assert payload["message"] == "人员识别未启用，疑似困人预警不可用"
        assert payload["person_evidence_policy"] == "model_required"
        assert payload["runtime_inference_verified"] is False
        assert payload["dnn_engine"] == "auto"
        assert payload["resource_plan"]["mode"] == "关闭"
        assert payload["resource_plan"]["cpu_only_max_channels"] == 0
    finally:
        restore_config(previous)


def test_ai_vision_preflight_reports_missing_model_and_safe_cpu_plan(tmp_path):
    previous = main_module.system_config
    missing_model = tmp_path / "missing-elevator-yolo.onnx"
    client = install_config(
        SystemConfig(
            ai_vision_enabled=True,
            ai_vision_model_path=str(missing_model),
            ai_vision_input_size=320,
            ai_vision_min_interval_seconds=1.0,
            ai_vision_trigger_mode="candidate",
            ai_vision_dnn_engine="classic",
        )
    )

    try:
        response = client.get("/api/config/ai-vision/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert payload["enabled"] is True
        assert payload["ready"] is False
        assert payload["status"] == "model_missing"
        assert payload["message"] == "模型文件不存在"
        assert payload["model_path"] == str(missing_model)
        assert payload["dnn_engine"] == "classic"
        assert payload["resource_plan"]["mode"] == "固定间隔人员检测"
        assert payload["trigger_mode"] == "always"
        assert payload["resource_plan"]["capacity_status"] == "requires_field_measurement"
        assert "cpu_only_max_channels" not in payload["resource_plan"]
        assert payload["resource_plan"]["estimated_cpu_increase_percent"] == {}
        assert "请先填写可访问的本地模型文件路径" in payload["warnings"]
    finally:
        restore_config(previous)


def test_ai_vision_preflight_accepts_existing_ultralytics_yolo_model(tmp_path):
    previous = main_module.system_config
    model_path = tmp_path / "elevator-yolo.pt"
    model_path.write_bytes(b"fake")
    client = install_config(
        SystemConfig(
            ai_vision_enabled=True,
            ai_vision_backend="ultralytics_yolo",
            ai_vision_model_path=str(model_path),
            ai_vision_input_size=320,
            ai_vision_min_interval_seconds=1.0,
            ai_vision_trigger_mode="candidate",
        )
    )

    try:
        response = client.get("/api/config/ai-vision/preflight")

        assert response.status_code == 200
        payload = response.json()
        assert payload["enabled"] is True
        assert payload["ready"] is True
        assert payload["status"] == "ready"
        assert payload["backend"] == "ultralytics_yolo"
        assert payload["model_path"] == str(model_path)
        assert "accelerators" in payload
        assert not any("鏆備笉鏀寔" in warning for warning in payload["warnings"])
    finally:
        restore_config(previous)


def test_ai_vision_preflight_warns_when_yolov8n_uses_320_input(tmp_path):
    previous = main_module.system_config
    model_path = tmp_path / "yolov8n.onnx"
    model_path.write_bytes(b"fake")
    client = install_config(
        SystemConfig(
            ai_vision_enabled=True,
            ai_vision_model_path=str(model_path),
            ai_vision_input_size=320,
            ai_vision_runtime="auto",
        )
    )

    try:
        response = client.get("/api/config/ai-vision/preflight")
        assert response.status_code == 200
        payload = response.json()
        assert payload["runtime"] == "auto"
        assert any("640" in w for w in payload["warnings"])
    finally:
        restore_config(previous)
