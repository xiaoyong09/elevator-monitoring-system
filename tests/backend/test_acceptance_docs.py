from pathlib import Path
import sys
from urllib.parse import unquote

from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.main import app  # noqa: E402


def test_pilot_acceptance_checklist_exists():
    assert Path("docs/pilot-acceptance-checklist.md").exists()


def test_windows_service_delivery_artifacts_exist():
    assert Path("deploy/windows/install_service.bat").exists()
    assert Path("deploy/windows/uninstall_service.bat").exists()
    assert Path("deploy/windows/backup_data.bat").exists()
    assert Path("deploy/windows/restore_data.bat").exists()
    assert Path("deploy/windows/run_preflight_check.bat").exists()
    assert Path("docs/windows-service-deployment.md").exists()


def test_formal_delivery_docs_exist():
    assert Path("docs/operator-runbook.md").exists()
    assert Path("docs/rollback-plan.md").exists()
    assert Path("docs/as-built-config.md").exists()
    assert Path("docs/maintenance-checklist.md").exists()


def test_portable_exe_delivery_artifacts_exist():
    assert Path("packaging/portable_exe.spec").exists()
    assert Path("deploy/windows/build_portable_exe.bat").exists()
    assert Path("docs/portable-exe-usage.md").exists()


def test_installer_delivery_artifacts_exist():
    assert Path("deploy/windows/build_installer_exe.bat").exists()
    assert Path("deploy/windows/install_portable_package.bat").exists()
    assert Path("docs/windows-installer-usage.md").exists()
    assert Path("packaging/installer_exe.spec").exists()


def test_field_guides_reference_preflight_before_smoke():
    guides = [
        Path("deploy/windows/README.md"),
        Path("部署测试指南.md"),
        Path("快速启动指南.md"),
        Path("docs/rtsp-field-runbook.md"),
        Path("docs/pilot-smoke-runner.md"),
        Path("docs/pilot-acceptance-checklist.md"),
        Path("docs/现场联调调试操作说明书.md"),
    ]

    for guide in guides:
        content = guide.read_text(encoding="utf-8")
        assert "run_preflight_check.bat" in content


def test_field_guides_do_not_pin_an_obsolete_release_or_hash():
    guides = [
        Path("快速启动指南.md"),
        Path("部署测试指南.md"),
        Path("docs/pilot-acceptance-checklist.md"),
    ]

    for guide in guides:
        content = guide.read_text(encoding="utf-8")
        assert "20260613-181632" not in content
        assert "05BB4297650BA46B4CFDBE5FDB7674311E92D7C49D9AAA77CDD7B647DF718E8F" not in content
        assert "release-<发布标识>.txt" in content


def test_field_docs_rtsp_runbook_download():
    client = TestClient(app)
    response = client.get("/api/field-docs/rtsp-runbook")
    assert response.status_code == 200
    assert "rtsp-field-runbook.md" in response.headers.get("content-disposition", "")


def test_field_docs_test_record_download():
    client = TestClient(app)
    response = client.get("/api/field-docs/test-record")
    assert response.status_code == 200
    content_disposition = response.headers.get("content-disposition", "")
    assert "测试记录表.md" in unquote(content_disposition)


def test_field_docs_unknown_key_returns_404():
    client = TestClient(app)
    response = client.get("/api/field-docs/unknown-doc")
    assert response.status_code == 404
