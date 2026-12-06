import uuid
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolate_runtime_config_path(monkeypatch):
    temp_root = Path.cwd() / "build" / "pytest-temp" / f"runtime-config-{uuid.uuid4().hex}"
    temp_root.mkdir(parents=True, exist_ok=True)
    config_path = temp_root / "system.json"

    monkeypatch.setattr("backend.api.config.CONFIG_PATH", config_path)
    monkeypatch.setattr("backend.main.CONFIG_PATH", config_path)

    yield
