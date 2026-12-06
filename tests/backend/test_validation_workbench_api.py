from pathlib import Path
import sys
from datetime import datetime
from io import BytesIO
import json
import zipfile

from fastapi.testclient import TestClient
import pytest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.models.alarm import Alarm, AlarmStatus, AlarmType  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.runtime_context import RuntimeContext, bind_runtime  # noqa: E402
from backend.services.validation_workbench_service import ValidationWorkbenchService  # noqa: E402


def make_alarm(alarm_id="alarm-1"):
    return Alarm(
        id=alarm_id,
        elevator_id="elevator-1",
        elevator_name="A1",
        alarm_type=AlarmType.TRAP,
        occurred_at=datetime(2026, 5, 8, 9, 30),
        status=AlarmStatus.PENDING,
        description="Possible trapped passenger",
        location="Building A",
        images=["evidence/alarm-1.jpg"],
    )


class FakeAlarmService:
    def __init__(self, alarms=None):
        self.alarms = alarms or {}

    def get_alarm(self, alarm_id):
        return self.alarms.get(alarm_id)


@pytest.fixture
def validation_client(tmp_path):
    previous_runtime = getattr(main_module.app.state, "runtime", None)
    runtime_root = tmp_path / "runtime"
    resource_root = tmp_path / "resource"
    runtime_root.mkdir()
    resource_root.mkdir()
    bind_runtime(
        main_module.app,
        RuntimeContext(
            system_config=SystemConfig(auth_enabled=False),
            runtime_root=runtime_root,
            resource_root=resource_root,
        ),
    )

    try:
        yield TestClient(main_module.app), runtime_root
    finally:
        main_module.app.state.runtime = previous_runtime


def test_validation_service_creates_default_manifest(tmp_path):
    service = ValidationWorkbenchService(tmp_path)

    result = service.get_manifest("default")

    assert result["manifest_name"] == "default"
    assert result["manifest"]["site_name"] == ""
    assert result["manifest"]["captured_at"] == ""
    assert result["manifest"]["notes"] == ""
    assert result["manifest"]["samples"] == []
    assert result["summary"]["overall"]["total_samples"] == 0


def test_validation_service_rejects_unsafe_manifest_name(tmp_path):
    service = ValidationWorkbenchService(tmp_path)

    with pytest.raises(ValueError):
        service.get_manifest("../bad")


def test_validation_service_appends_alarm_sample(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    alarm = make_alarm()

    result = service.append_alarm_sample("default", alarm)

    sample = result["manifest"]["samples"][0]
    assert sample["sample_id"] == "alarm-alarm-1"
    assert sample["alarm_type"] == "trap"
    assert sample["source"] == "evidence/alarm-1.jpg"
    assert sample["expected"] is True
    assert sample["predicted"] is True
    assert sample["review_status"] == "pending"
    assert sample["alarm_id"] == "alarm-1"
    assert sample["elevator_id"] == "elevator-1"
    assert sample["elevator_name"] == "A1"
    assert sample["occurred_at"] == "2026-05-08T09:30:00"
    assert result["summary"]["overall"]["total_samples"] == 0
    assert result["summary"]["review_counts"]["pending"] == 1


def test_validation_service_makes_duplicate_alarm_sample_ids_unique(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    alarm = make_alarm()

    first = service.append_alarm_sample("default", alarm)
    second = service.append_alarm_sample("default", alarm)

    assert first["manifest"]["samples"][0]["sample_id"] == "alarm-alarm-1"
    assert second["manifest"]["samples"][1]["sample_id"] == "alarm-alarm-1-2"


def test_validation_service_preserves_sample_review_status(tmp_path):
    service = ValidationWorkbenchService(tmp_path)

    result = service.save_manifest(
        "default",
        {
            "samples": [
                {
                    "sample_id": "excluded-001",
                    "alarm_type": "trap",
                    "expected": True,
                    "predicted": True,
                    "review_status": "excluded",
                }
            ],
        },
    )

    sample = result["manifest"]["samples"][0]
    assert sample["review_status"] == "excluded"
    assert result["summary"]["review_counts"]["excluded"] == 1


def test_validation_service_preserves_reviewer_and_evidence_fields(tmp_path):
    service = ValidationWorkbenchService(tmp_path)

    result = service.save_manifest(
        "default",
        {
            "reviewer": "operator-a",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "expected": True,
                    "predicted": True,
                    "review_status": "confirmed",
                    "reviewer": "operator-a",
                    "reviewed_at": "2026-05-08T10:00:00",
                    "evidence_images": ["evidence/a.jpg", "evidence/b.jpg"],
                    "alarm_id": "alarm-1",
                    "source": "evidence/a.jpg",
                }
            ],
        },
    )

    sample = result["manifest"]["samples"][0]
    assert result["manifest"]["reviewer"] == "operator-a"
    assert sample["reviewer"] == "operator-a"
    assert sample["reviewed_at"] == "2026-05-08T10:00:00"
    assert sample["evidence_images"] == ["evidence/a.jpg", "evidence/b.jpg"]


def test_validation_service_alarm_sample_preserves_evidence_images(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    alarm = make_alarm()

    result = service.append_alarm_sample("default", alarm)

    sample = result["manifest"]["samples"][0]
    assert sample["source"] == "evidence/alarm-1.jpg"
    assert sample["evidence_images"] == ["evidence/alarm-1.jpg"]


def test_validation_service_exports_evidence_index(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    service.save_manifest(
        "default",
        {
            "reviewer": "operator-a",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "source": "evidence/a.jpg",
                    "expected": True,
                    "predicted": True,
                    "review_status": "confirmed",
                    "reviewer": "operator-a",
                    "reviewed_at": "2026-05-08T10:00:00",
                    "evidence_images": ["evidence/a.jpg"],
                    "alarm_id": "alarm-1",
                }
            ],
        },
    )

    index = service.export_evidence_index("default")

    assert index["manifest_name"] == "default"
    assert index["items"][0]["sample_id"] == "trap-001"
    assert index["items"][0]["alarm_id"] == "alarm-1"
    assert index["items"][0]["evidence_images"] == ["evidence/a.jpg"]
    assert index["items"][0]["reviewer"] == "operator-a"
    assert "trap-001" in index["markdown"]
    assert "operator-a" in index["markdown"]


def test_validation_service_exports_acceptance_package_zip(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    service.save_manifest(
        "default",
        {
            "site_name": "site-a",
            "reviewer": "operator-a",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "source": "evidence/a.jpg",
                    "expected": True,
                    "predicted": True,
                    "review_status": "confirmed",
                    "reviewer": "operator-a",
                    "reviewed_at": "2026-05-08T10:00:00",
                    "evidence_images": ["evidence/a.jpg"],
                    "alarm_id": "alarm-1",
                }
            ],
        },
    )

    package = service.export_acceptance_package("default")

    with zipfile.ZipFile(BytesIO(package)) as archive:
        names = set(archive.namelist())
        assert "default-验收报告.md" in names
        assert "default-验收数据.json" in names
        assert "default-证据索引.md" in names
        assert "default-证据索引数据.json" in names
        evidence_index = json.loads(archive.read("default-证据索引数据.json").decode("utf-8"))
        assert evidence_index["items"][0]["sample_id"] == "trap-001"


def test_validation_service_exports_acceptance_package_with_evidence_files(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    (evidence_dir / "a.jpg").write_bytes(b"evidence-a")
    service.save_manifest(
        "default",
        {
            "site_name": "site-a",
            "reviewer": "operator-a",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "source": "evidence/a.jpg",
                    "expected": True,
                    "predicted": True,
                    "review_status": "confirmed",
                    "reviewer": "operator-a",
                    "reviewed_at": "2026-05-08T10:00:00",
                    "evidence_images": ["evidence/a.jpg", "evidence/missing.jpg"],
                    "alarm_id": "alarm-1",
                }
            ],
        },
    )

    package = service.export_acceptance_package("default")

    with zipfile.ZipFile(BytesIO(package)) as archive:
        assert "evidence/a.jpg" in archive.namelist()
        assert archive.read("evidence/a.jpg") == b"evidence-a"
        evidence_index = json.loads(archive.read("default-证据索引数据.json").decode("utf-8"))
        assert evidence_index["items"][0]["evidence_files"] == [
            {
                "source_path": "evidence/a.jpg",
                "package_path": "evidence/a.jpg",
                "status": "packaged",
            },
            {
                "source_path": "evidence/missing.jpg",
                "package_path": "",
                "status": "missing",
            },
        ]


def test_validation_api_returns_default_manifest(validation_client):
    client, _ = validation_client

    response = client.get("/api/validation/manifests/default")

    assert response.status_code == 200
    payload = response.json()
    assert payload["manifest_name"] == "default"
    assert payload["manifest"]["samples"] == []
    assert payload["summary"]["overall"]["total_samples"] == 0


def test_validation_api_persists_samples_and_summary(validation_client):
    client, runtime_root = validation_client
    manifest = {
        "site_name": "site-a",
        "captured_at": "2026-05-08",
        "notes": "field trial",
        "samples": [
            {
                "sample_id": "trap-001",
                "alarm_type": "trap",
                "source": "videos/trap-001.mp4",
                "expected": True,
                "predicted": False,
                "notes": "missed trap sample",
            }
        ],
    }

    response = client.put("/api/validation/manifests/default", json=manifest)

    assert response.status_code == 200
    payload = response.json()
    assert payload["manifest"]["site_name"] == "site-a"
    assert payload["summary"]["overall"]["false_negatives"] == 1
    assert (runtime_root / "data" / "validation" / "default.json").exists()

    followup = client.get("/api/validation/manifests/default")
    assert followup.status_code == 200
    assert followup.json()["manifest"]["samples"][0]["sample_id"] == "trap-001"


def test_validation_api_appends_sample_from_alarm(validation_client):
    client, runtime_root = validation_client
    main_module.app.state.runtime.alarm_service = FakeAlarmService({"alarm-1": make_alarm()})

    response = client.post("/api/validation/manifests/default/samples/from-alarm/alarm-1")

    assert response.status_code == 200
    payload = response.json()
    sample = payload["manifest"]["samples"][0]
    assert sample["sample_id"] == "alarm-alarm-1"
    assert sample["alarm_id"] == "alarm-1"
    assert sample["elevator_name"] == "A1"
    assert sample["review_status"] == "pending"
    assert payload["summary"]["overall"]["true_positives"] == 0
    assert payload["summary"]["review_counts"]["pending"] == 1
    saved = runtime_root / "data" / "validation" / "default.json"
    assert "alarm-alarm-1" in saved.read_text(encoding="utf-8")


def test_validation_api_returns_404_for_missing_alarm(validation_client):
    client, _ = validation_client
    main_module.app.state.runtime.alarm_service = FakeAlarmService()

    response = client.post("/api/validation/manifests/default/samples/from-alarm/missing")

    assert response.status_code == 404


def test_validation_api_export_contains_manifest_and_summary(validation_client):
    client, _ = validation_client

    response = client.get("/api/validation/manifests/default/export")

    assert response.status_code == 200
    payload = response.json()
    assert payload["manifest"]["samples"] == []
    assert payload["summary"]["overall"]["total_samples"] == 0


def test_validation_service_exports_markdown_report(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    service.save_manifest(
        "default",
        {
            "site_name": "site-a",
            "captured_at": "2026-05-08",
            "notes": "field trial",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "source": "evidence/trap-001.jpg",
                    "expected": True,
                    "predicted": True,
                    "notes": "reviewed",
                    "alarm_id": "alarm-1",
                    "review_status": "pending",
                }
            ],
        },
    )

    report = service.export_markdown_report("default")

    assert "# 识别验收报告：default" in report
    assert "site-a" in report
    assert "总样本" in report
    assert "待复核样本" in report
    assert "复核状态" in report
    assert "trap-001" in report
    assert "alarm-1" in report
    assert "待复核" in report


def test_validation_api_exports_markdown_report(validation_client):
    client, _ = validation_client
    client.put(
        "/api/validation/manifests/default",
        json={
            "site_name": "site-a",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "source": "evidence/trap-001.jpg",
                    "expected": True,
                    "predicted": True,
                }
            ],
        },
    )

    response = client.get("/api/validation/manifests/default/report.md")

    assert response.status_code == 200
    assert "text/markdown" in response.headers["content-type"]
    assert "trap-001" in response.text
    assert "识别验收报告" in response.text


def test_validation_api_exports_acceptance_package_zip(validation_client):
    client, runtime_root = validation_client
    evidence_dir = runtime_root / "evidence"
    evidence_dir.mkdir()
    (evidence_dir / "trap-001.jpg").write_bytes(b"runtime-evidence")
    client.put(
        "/api/validation/manifests/default",
        json={
            "site_name": "site-a",
            "samples": [
                {
                    "sample_id": "trap-001",
                    "alarm_type": "trap",
                    "source": "evidence/trap-001.jpg",
                    "expected": True,
                    "predicted": True,
                    "review_status": "confirmed",
                    "evidence_images": ["evidence/trap-001.jpg"],
                }
            ],
        },
    )

    response = client.get("/api/validation/manifests/default/acceptance-package.zip")

    assert response.status_code == 200
    assert "application/zip" in response.headers["content-type"]
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        assert "default-验收报告.md" in archive.namelist()
        assert "default-证据索引数据.json" in archive.namelist()
        assert "evidence/trap-001.jpg" in archive.namelist()
        assert archive.read("evidence/trap-001.jpg") == b"runtime-evidence"



def test_validation_api_rejects_unsafe_manifest_name(validation_client):
    client, _ = validation_client

    response = client.get("/api/validation/manifests/..%2Fbad")

    assert response.status_code == 400


def test_validation_write_route_requires_operator_token(tmp_path):
    previous_runtime = getattr(main_module.app.state, "runtime", None)
    runtime_root = tmp_path / "runtime"
    runtime_root.mkdir()
    bind_runtime(
        main_module.app,
        RuntimeContext(
            system_config=SystemConfig(auth_enabled=True, operator_token="secret-token"),
            runtime_root=runtime_root,
            resource_root=tmp_path / "resource",
        ),
    )
    client = TestClient(main_module.app)

    try:
        response = client.put("/api/validation/manifests/default", json={"samples": []})
        assert response.status_code == 401
        alarm_response = client.post("/api/validation/manifests/default/samples/from-alarm/alarm-1")
        assert alarm_response.status_code == 401

        allowed = client.put(
            "/api/validation/manifests/default",
            json={"samples": []},
            headers={"X-Operator-Token": "secret-token"},
        )
        assert allowed.status_code == 200
    finally:
        main_module.app.state.runtime = previous_runtime
