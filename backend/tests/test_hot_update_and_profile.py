import io
import json
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient
import pytest

from backend.main import app
from backend.models.config import SystemConfig
from backend.models.elevator import (
    Elevator,
    ElevatorCalibration,
    ElevatorConfig,
    ROIPosition,
)
from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime
from backend.services.database import DatabaseService
from backend.services.elevator_service import ElevatorService
from backend.services.hot_update_service import HotUpdateService
from scripts.hot_update import apply_local_patch, build_frontend_patch
from scripts.launcher import (
    choose_runtime_root,
    resolve_active_frontend_dist,
    resolve_persistent_data_root,
)


def _make_zip_bytes(files: dict[str, bytes | str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buf.getvalue()


def test_persistent_data_dir_env_overrides_app_dir(monkeypatch, tmp_path):
    custom_data_dir = (tmp_path / "persistent-field-data").resolve()
    monkeypatch.setenv("ELEVATOR_MONITOR_DATA_DIR", str(custom_data_dir))

    app_dir = tmp_path / "app-v1"
    assert resolve_persistent_data_root() == custom_data_dir
    assert choose_runtime_root(app_dir, app_dir_writable=True) == custom_data_dir


def test_resolve_active_frontend_dist_prefers_hot_update_overlay(tmp_path):
    resource_root = tmp_path / "resources"
    runtime_root = tmp_path / "runtime"
    bundled = resource_root / "frontend" / "dist"
    bundled.mkdir(parents=True)
    (bundled / "index.html").write_text("bundled", encoding="utf-8")

    assert resolve_active_frontend_dist(resource_root, runtime_root) == bundled

    overlay = runtime_root / "hot_updates" / "frontend" / "active"
    overlay.mkdir(parents=True)
    (overlay / "index.html").write_text("hot", encoding="utf-8")

    assert resolve_active_frontend_dist(resource_root, runtime_root) == overlay


def test_hot_update_service_rejects_traversal_and_bad_sha(tmp_path):
    service = HotUpdateService(
        runtime_root=tmp_path / "runtime",
        bundled_frontend_dist=tmp_path / "bundled",
        config_path=tmp_path / "runtime" / "config" / "system.json",
    )

    bad_traversal = _make_zip_bytes({
        "index.html": "<html></html>",
        "../evil.txt": "nope",
    })
    with pytest.raises(ValueError, match="越界"):
        service.apply_frontend_patch(bad_traversal)

    valid_zip = _make_zip_bytes({"index.html": "<html>v1</html>"})
    with pytest.raises(ValueError, match="SHA256"):
        service.apply_frontend_patch(valid_zip, expected_sha256="deadbeef")


def test_hot_update_service_apply_strips_dist_wrapper_and_rolls_back(tmp_path):
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    (bundled / "index.html").write_text("<html>bundled</html>", encoding="utf-8")

    service = HotUpdateService(
        runtime_root=tmp_path / "runtime",
        bundled_frontend_dist=bundled,
        config_path=tmp_path / "runtime" / "config" / "system.json",
    )

    v1_zip = _make_zip_bytes({
        "dist/index.html": "<html>v1</html>",
        "dist/assets/app.js": "console.log('v1')",
        "dist/hot-update-manifest.json": json.dumps({"version": "ui-1.0.1"}),
    })
    res1 = service.apply_frontend_patch(v1_zip)
    assert res1["applied_version"] == "ui-1.0.1"
    assert (service.get_active_frontend_dist() / "index.html").read_text(encoding="utf-8") == "<html>v1</html>"

    v2_zip = _make_zip_bytes({
        "index.html": "<html>v2</html>",
        "hot-update-manifest.json": json.dumps({"version": "ui-1.0.2"}),
    })
    res2 = service.apply_frontend_patch(v2_zip)
    assert res2["applied_version"] == "ui-1.0.2"
    assert (service.get_active_frontend_dist() / "index.html").read_text(encoding="utf-8") == "<html>v2</html>"

    rb1 = service.rollback_frontend_patch("ui-1.0.1")
    assert rb1["restored_version"] == "ui-1.0.1"
    assert (service.get_active_frontend_dist() / "index.html").read_text(encoding="utf-8") == "<html>v1</html>"

    rb_bundled = service.rollback_frontend_patch("bundled")
    assert rb_bundled["mode"] == "bundled"
    assert rb_bundled["frontend_hot_update_active"] is False
    assert service.get_active_frontend_dist() == bundled


def test_api_hot_update_and_field_profile_roundtrip(tmp_path):
    orig_runtime = getattr(app.state, "runtime", None)
    orig_hot = getattr(app.state, "hot_update_service", None)

    runtime_root = tmp_path / "runtime-a"
    bundled_dist = tmp_path / "bundled-dist"
    (bundled_dist / "assets").mkdir(parents=True)
    (bundled_dist / "index.html").write_text('<!doctype html><script src="/assets/bundled.js"></script>', encoding="utf-8")
    (bundled_dist / "assets" / "bundled.js").write_text("window.__VER='bundled';", encoding="utf-8")

    cfg_path = runtime_root / "config" / "system.json"
    cfg_path.parent.mkdir(parents=True)
    cfg = SystemConfig(
        db_path=str(runtime_root / "data" / "elevator.db"),
        auth_enabled=True,
        operator_token="secret-token-a",
        wechat_app_secret="wx-secret-a",
        alarm_cooldown=180,
    )
    cfg.save(str(cfg_path))
    db = DatabaseService(cfg.db_path)

    assignee = db.create_assignee(name="张工", phone="13800138000")
    elevator = Elevator(
        id="elev-roi-1",
        name="A栋1号梯",
        location="大堂西侧",
        building="A栋",
        floor="1F",
        rtsp_url="rtsp://192.168.1.50:554/stream1",
        assignee_id=assignee.id,
        config=ElevatorConfig(suspect_threshold=75, door_block_time=45),
        rois=[
            ROIPosition(x=10, y=20, width=300, height=400, type="door", name="轿厢门", frame_width=1280, frame_height=720),
            ROIPosition(x=50, y=60, width=100, height=80, type="inside", name="轿厢内", frame_width=1280, frame_height=720),
        ],
        last_calibration=ElevatorCalibration(mode="auto", sample_count=30),
    )
    db.save_elevator(elevator)

    class _StubAlarmService:
        pass

    elev_service = ElevatorService(db_service=db, alarm_service=_StubAlarmService(), system_config=cfg)
    hot_service = HotUpdateService(runtime_root=runtime_root, bundled_frontend_dist=bundled_dist, config_path=cfg_path)

    runtime_ctx = RuntimeContext(
        system_config=cfg,
        db_service=db,
        elevator_service=elev_service,
        runtime_root=runtime_root,
        config_path=cfg_path,
        frontend_dist=bundled_dist,
    )
    bind_runtime(app, runtime_ctx)
    bind_fallback_runtime(runtime_ctx)
    app.state.hot_update_service = hot_service

    try:
        client = TestClient(app)
        headers = {"X-Operator-Token": "secret-token-a"}

        # 1. Verify bundled HTML is served first
        assert "bundled.js" in client.get("/").text
        assert client.get("/assets/bundled.js").text == "window.__VER='bundled';"

        # 2. Apply hot-update ZIP via API without restarting server
        patch_src = tmp_path / "patch-src"
        (patch_src / "assets").mkdir(parents=True)
        (patch_src / "index.html").write_text('<!doctype html><script src="/assets/hot.js"></script>', encoding="utf-8")
        (patch_src / "assets" / "hot.js").write_text("window.__VER='hot-1';", encoding="utf-8")
        built = build_frontend_patch(patch_src, output_path=tmp_path / "ui.zip", version="ui-test-99")

        apply_resp = client.post(
            "/api/system/hot-update/frontend",
            params={"filename": "ui.zip", "expected_sha256": built["sha256"]},
            content=Path(built["output"]).read_bytes(),
            headers=headers,
        )
        assert apply_resp.status_code == 200
        assert apply_resp.json()["applied_version"] == "ui-test-99"
        assert "hot.js" in client.get("/").text
        assert client.get("/assets/hot.js").text == "window.__VER='hot-1';"

        # 3. Roll back to bundled version via API
        rb_resp = client.post("/api/system/hot-update/frontend/rollback", json={"target_version": "bundled"}, headers=headers)
        assert rb_resp.status_code == 200
        assert "bundled.js" in client.get("/").text

        # 4. Export profile (secrets redacted by default)
        export_resp = client.get("/api/system/field-profile/export")
        assert export_resp.status_code == 200
        exported = export_resp.json()
        assert exported["system_config"]["operator_token"] == ""
        assert exported["system_config"]["wechat_app_secret"] == ""
        assert exported["system_config"]["alarm_cooldown"] == 180
        assert len(exported["elevators"]) == 1
        assert len(exported["elevators"][0]["rois"]) == 2

        # 5. Simulate fresh install with different operator token and blank DB, then import profile
        runtime_b = tmp_path / "runtime-b"
        cfg_b_path = runtime_b / "config" / "system.json"
        cfg_b_path.parent.mkdir(parents=True)
        cfg_b = SystemConfig(
            db_path=str(runtime_b / "data" / "elevator.db"),
            auth_enabled=True,
            operator_token="fresh-install-token-b",
            alarm_cooldown=120,
        )
        cfg_b.save(str(cfg_b_path))
        db_b = DatabaseService(cfg_b.db_path)
        elev_b = ElevatorService(db_service=db_b, alarm_service=_StubAlarmService(), system_config=cfg_b)
        hot_b = HotUpdateService(runtime_root=runtime_b, bundled_frontend_dist=bundled_dist, config_path=cfg_b_path)
        ctx_b = RuntimeContext(
            system_config=cfg_b,
            db_service=db_b,
            elevator_service=elev_b,
            runtime_root=runtime_b,
            config_path=cfg_b_path,
            frontend_dist=bundled_dist,
        )
        bind_runtime(app, ctx_b)
        bind_fallback_runtime(ctx_b)
        app.state.hot_update_service = hot_b

        import_resp = client.post(
            "/api/system/field-profile/import",
            json=exported,
            headers={"X-Operator-Token": "fresh-install-token-b"},
        )
        assert import_resp.status_code == 200
        imp = import_resp.json()
        assert imp["imported_elevators"] == 1
        assert imp["imported_rois"] == 2
        assert imp["imported_assignees"] == 1
        assert Path(imp["backup_path"]).is_file()

        # Secrets on destination stay intact, ROIs + settings + cache restored!
        assert cfg_b.operator_token == "fresh-install-token-b"
        assert cfg_b.alarm_cooldown == 180
        restored = elev_b.get_elevator("elev-roi-1")
        assert restored is not None
        assert len(restored.rois) == 2
        assert restored.rois[0].x == 10 and restored.rois[0].width == 300
        assert restored.assignee_id == assignee.id
    finally:
        if orig_runtime is not None:
            bind_runtime(app, orig_runtime)
            bind_fallback_runtime(orig_runtime)
        app.state.hot_update_service = orig_hot


def test_apply_local_patch_protects_data_and_rolls_back_on_failed_health(tmp_path):
    app_dir = tmp_path / "app"
    (app_dir / "backend").mkdir(parents=True)
    target_py = app_dir / "backend" / "mod.py"
    target_py.write_text("VERSION = 1\n", encoding="utf-8")

    # Protected directory modification is rejected
    bad_pkg = tmp_path / "bad.zip"
    bad_pkg.write_bytes(_make_zip_bytes({"data/elevator.db": "corrupt"}))
    with pytest.raises(ValueError, match="受保护"):
        apply_local_patch(bad_pkg, app_dir)

    # Unhealthy service triggers automatic rollback
    good_pkg = tmp_path / "good.zip"
    good_pkg.write_bytes(_make_zip_bytes({"backend/mod.py": "VERSION = 2\n"}))
    res = apply_local_patch(
        good_pkg,
        app_dir,
        health_url="http://127.0.0.1:1/never-healthy",
        health_timeout=0.3,
    )
    assert res["ok"] is False
    assert res["rolled_back"] is True
    assert target_py.read_text(encoding="utf-8") == "VERSION = 1\n"
