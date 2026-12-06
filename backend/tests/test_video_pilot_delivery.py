import json
from pathlib import Path
import zipfile

import pytest

from backend.api.config import _build_ai_vision_resource_plan
from backend.models.config import SystemConfig
from scripts.video_pilot_installer import EXE_NAME, install
from scripts.video_pilot_launcher import prepare_config


def test_resource_advice_preserves_640_and_does_not_invent_capacity():
    plan = _build_ai_vision_resource_plan(SystemConfig(ai_vision_enabled=True, ai_vision_input_size=640))
    assert plan["recommended_input_size"] == 640
    assert plan["estimated_cpu_increase_percent"] == {}
    assert "cpu_only_max_channels" not in plan
    assert plan["capacity_status"] == "requires_field_measurement"


def test_pilot_installer_refuses_existing_unrelated_directory(tmp_path):
    target = tmp_path / "legacy"
    target.mkdir()
    original = target / "system.json"
    original.write_text("existing field state")
    with pytest.raises(RuntimeError, match="NEW empty"):
        install(tmp_path / "absent.zip", target)
    assert original.read_text() == "existing field state"


def test_pilot_installer_rejects_path_traversal_before_extraction(tmp_path):
    payload = tmp_path / "payload.zip"
    with zipfile.ZipFile(payload, "w") as archive:
        archive.writestr(EXE_NAME, "example")
        archive.writestr("../escape.txt", "bad")
    target = (tmp_path / "install").resolve()
    with pytest.raises(RuntimeError, match="Unsafe"):
        install(payload, target)
    assert not (tmp_path / "escape.txt").exists()
    assert not target.exists()


def test_moved_pilot_resolves_model_and_keeps_generated_token(tmp_path):
    resources, runtime = tmp_path / "新安装目录", tmp_path / "运行 数据"
    (resources / "config").mkdir(parents=True)
    model = resources / "assets/models/yolov8n.onnx"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"test-model-path-only")
    (resources / "config/system.json").write_text(json.dumps({
        "ai_vision_enabled": True, "ai_vision_input_size": 640,
        "ai_vision_model_path": "C:/absent-old-install/assets/models/yolov8n.onnx"}), encoding="utf-8")
    path = prepare_config(resources, runtime)
    first = json.loads(path.read_text(encoding="utf-8"))
    assert Path(first["ai_vision_model_path"]) == model.resolve()
    assert first["operator_token"]
    prepare_config(resources, runtime)
    assert json.loads(path.read_text(encoding="utf-8"))["operator_token"] == first["operator_token"]
