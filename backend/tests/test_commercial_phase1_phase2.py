"""Tests for Phase 1 (disk cleanup + hot SQLite backup) & Phase 2 (commercial readiness suite)."""

from __future__ import annotations

from datetime import date, timedelta
import os
from pathlib import Path
import sqlite3
import sys
import zipfile

from fastapi.testclient import TestClient
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.core.ebike_detector import EBikeService
from backend.core.onnx_runtime_backend import detect_accelerator_capabilities
from backend.services.admin_rbac_service import AdminRbacService, RateLimitError
from backend.services.escalation_channel_service import EscalationChannelService
from backend.services.license_service import LicenseService, get_machine_id, issue_license
from backend.services.storage_maintenance_service import StorageMaintenanceService
from backend.utils.secret_vault import SecretVault, is_encrypted_value, mask_secret


def test_secret_vault_roundtrip_and_masking(tmp_path: Path):
    vault = SecretVault(tmp_path)
    secret = "rtsp_pass_9981_!@#"
    cipher = vault.encrypt(secret)
    assert cipher.startswith("enc:v1:")
    assert cipher != secret
    assert is_encrypted_value(cipher)
    assert vault.decrypt(cipher) == secret
    # Plaintext legacy passthrough
    assert vault.decrypt("legacy_plain") == "legacy_plain"
    assert mask_secret("abcdefgh1234") == "abc***234"


def test_storage_cleanup_and_hot_sqlite_backup(tmp_path: Path):
    data_dir = tmp_path / "data"
    logs_dir = tmp_path / "logs"
    evidence_dir = data_dir / "evidence"
    evidence_dir.mkdir(parents=True)
    logs_dir.mkdir(parents=True)
    (tmp_path / "config").mkdir(parents=True)
    (tmp_path / "config" / "system.json").write_text('{"port": 8000}', encoding="utf-8")

    # Create active SQLite DB
    db_path = data_dir / "elevator.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO t (name) VALUES ('elev_1')")
    conn.commit()
    conn.close()

    old_ts = (date.today() - timedelta(days=45)).strftime("%Y-%m-%d")
    # Create old and fresh evidence + rotated log + logs/alarms artifact + non-rotated .txt log
    alarms_log_dir = logs_dir / "alarms" / old_ts / "elevator-test"
    alarms_log_dir.mkdir(parents=True)
    old_alarm_clip = alarms_log_dir / "trap_old.mp4"
    old_img = evidence_dir / "old_capture.jpg"
    fresh_img = evidence_dir / "fresh_capture.jpg"
    old_log = logs_dir / "app.log.1"
    notes_txt = logs_dir / "readme_notes.txt"
    old_img.write_bytes(b"old-data-123")
    old_alarm_clip.write_bytes(b"old-video-123")
    fresh_img.write_bytes(b"fresh-data")
    old_log.write_text("stale log", encoding="utf-8")
    notes_txt.write_text("keep non-rotated txt", encoding="utf-8")

    import time

    past = time.time() - (45 * 86400)
    os.utime(old_img, (past, past))
    os.utime(old_alarm_clip, (past, past))
    os.utime(old_log, (past, past))
    os.utime(notes_txt, (past, past))

    svc = StorageMaintenanceService(tmp_path, db_path=db_path)
    svc.update_policy({"evidence_retention_days": 30, "log_retention_days": 14, "backup_retention_count": 2})

    cleanup = svc.run_cleanup()
    assert cleanup["removed_files"] >= 3
    assert not old_img.exists()
    assert not old_alarm_clip.exists()
    assert not old_log.exists()
    assert fresh_img.exists()
    assert notes_txt.exists()

    # Hot SQLite backups & pruning to count=2
    b1 = svc.create_backup(reason="t1")
    b2 = svc.create_backup(reason="t2")
    b3 = svc.create_backup(reason="t3")
    assert Path(b3["path"]).is_file()
    with zipfile.ZipFile(b3["path"], "r") as zf:
        names = set(zf.namelist())
        assert "data/elevator.db" in names
        assert "config/system.json" in names
        assert "manifest.json" in names
    assert len(svc.list_backups()) == 2
    assert b1 or b2


def test_admin_rbac_roles_and_rate_limiting(tmp_path: Path):
    db_path = tmp_path / "rbac.db"
    rbac = AdminRbacService(str(db_path), max_failures=3, window_seconds=120, lockout_seconds=300)

    op = rbac.create_account(username="ops_1", display_name="张运维", password="StrongPassword123", role="operator")
    aud = rbac.create_account(username="audit_1", display_name="李审计", password="AuditPassword123", role="auditor")
    assert op["permissions"]["write"] is True
    assert op["permissions"]["manage_rbac"] is False
    assert aud["permissions"]["write"] is False

    # Authenticate & verify session
    sess = rbac.authenticate(username="ops_1", password="StrongPassword123", client_key="127.0.0.1")
    verified = rbac.verify_session(sess["session_token"])
    assert verified is not None
    assert verified["role"] == "operator"

    # Rate limit after 3 bad attempts
    for _ in range(3):
        with pytest.raises(PermissionError):
            rbac.authenticate(username="ops_1", password="wrong_password", client_key="10.0.0.5")
    with pytest.raises(RateLimitError):
        rbac.authenticate(username="ops_1", password="StrongPassword123", client_key="10.0.0.5")


def test_onnx_accelerator_probe():
    caps = detect_accelerator_capabilities()
    assert "recommended_provider" in caps
    assert caps["suggested_max_streams"] >= 4
    assert isinstance(caps["available_providers"], list)


def test_ebike_multiframe_confirmation_cooldown_and_relay(tmp_path: Path):
    svc = EBikeService(tmp_path)
    called_relays = []
    svc.update_settings(
        {
            "enabled": True,
            "confidence_threshold": 0.5,
            "min_confirm_frames": 3,
            "confirm_window_seconds": 5.0,
            "cooldown_seconds": 60.0,
            "voice_deterrence_enabled": True,
            "relay_webhook_url": "http://192.168.1.90/hold",
            "relay_hold_seconds": 15,
        }
    )

    class _Resp:
        status_code = 200

    poster = lambda url, json: (called_relays.append((url, json)), _Resp())[1]
    dets = [{"class_id": 3, "label": "motorcycle", "confidence": 0.88}]

    r1 = svc.process_detections("el-1", dets, now=100.0, relay_post=poster)
    r2 = svc.process_detections("el-1", dets, now=100.5, relay_post=poster)
    assert r1["triggered"] is False
    assert r2["triggered"] is False

    r3 = svc.process_detections("el-1", dets, now=101.0, relay_post=poster)
    assert r3["triggered"] is True
    assert r3["voice_deterrence"] is True
    assert r3["relay_status"] == "triggered"
    assert len(called_relays) == 1

    # Suppressed during cooldown
    r4 = svc.process_detections("el-1", dets, now=105.0, relay_post=poster)
    assert r4["triggered"] is False
    assert r4["cooldown_active"] is True


def test_escalation_channels_encrypts_secrets_and_dispatches(tmp_path: Path):
    svc = EscalationChannelService(tmp_path)
    saved = svc.update_config(
        {
            "enabled": True,
            "voice_call_enabled": True,
            "voice_call_webhook_url": "https://voice.example.local/call",
            "voice_call_api_key": "voice_secret_token_9911",
            "sms_enabled": True,
            "sms_webhook_url": "https://sms.example.local/send",
            "sms_api_key": "sms_secret_token_8822",
            "default_recipients": ["13800138000"],
        }
    )
    assert "9911" not in saved["voice_call_api_key"]
    assert saved["voice_call_api_key_configured"] is True

    raw_file = (tmp_path / "data" / "escalation_config.json").read_text(encoding="utf-8")
    assert "voice_secret_token_9911" not in raw_file
    assert "enc:v1:" in raw_file

    dispatched_calls = []

    class _Ok:
        status_code = 200

    res = svc.dispatch_escalation(
        {"id": "alarm-99", "elevator_name": "2号梯", "alarm_type": "trap"},
        http_post=lambda url, headers, json, timeout: (dispatched_calls.append((url, headers, json)), _Ok())[1],
    )
    assert res["dispatched"] is True
    assert len(dispatched_calls) == 2
    assert dispatched_calls[0][1]["X-Api-Key"] == "voice_secret_token_9911"
    assert dispatched_calls[1][1]["X-Api-Key"] == "sms_secret_token_8822"
    assert len(svc.list_history()) == 1


def test_license_signing_tamper_detection_and_quota(tmp_path: Path):
    svc = LicenseService(tmp_path)
    # Default trial allows creation without commercial binding
    assert svc.get_status()["status"] == "community_trial"
    assert svc.check_elevator_quota(100)["allowed"] is True

    key = issue_license(
        customer_name="滨江花园物业",
        tier="standard",
        max_elevators=2,
        expires_at="2099-12-31",
        machine_id=get_machine_id(),
    )
    tampered = key[:-2] + ("AA" if not key.endswith("AA") else "BB")
    assert svc.verify_license_key(tampered)["status"] == "invalid_signature"

    activated = svc.activate_license(key)
    assert activated["valid"] is True
    assert activated["max_elevators"] == 2
    assert svc.check_elevator_quota(1)["allowed"] is True
    assert svc.check_elevator_quota(2)["allowed"] is False


def test_commercial_api_endpoints_and_license_quota_integration(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ELEVATOR_MONITOR_RUNTIME_ROOT", str(tmp_path))
    monkeypatch.setenv("ELEVATOR_MONITOR_ALLOW_OPEN_WRITE", "1")
    from backend.main import app
    from backend.models.config import SystemConfig
    from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_fallback_runtime
    from backend.services.alarm_service import AlarmService
    from backend.services.database import DatabaseService
    from backend.services.elevator_service import ElevatorService
    from backend.services.host_watchdog_service import HostWatchdogService

    db_path = tmp_path / "data" / "test.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=False,
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
    )
    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)

    prev_runtime = getattr(app.state, "runtime", None)
    prev_fallback = get_fallback_runtime()
    state_keys = (
        "storage_maintenance_service",
        "ebike_service",
        "escalation_channel_service",
        "license_service",
        "host_watchdog_service",
        "admin_rbac_service",
        "secret_vault",
    )
    prev_state = {k: getattr(app.state, k, None) for k in state_keys}

    isolated_runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        runtime_root=tmp_path,
        resource_root=ROOT,
        work_order_service=elevator_service.work_order_service,
    )
    try:
        bind_runtime(app, isolated_runtime)
        bind_fallback_runtime(isolated_runtime)
        app.state.secret_vault = SecretVault(tmp_path)
        app.state.storage_maintenance_service = StorageMaintenanceService(tmp_path, db_path=db_path)
        app.state.ebike_service = EBikeService(tmp_path)
        app.state.escalation_channel_service = EscalationChannelService(tmp_path, vault=app.state.secret_vault)
        app.state.license_service = LicenseService(tmp_path)
        app.state.host_watchdog_service = HostWatchdogService(tmp_path, vault=app.state.secret_vault)
        app.state.admin_rbac_service = AdminRbacService(str(tmp_path / "data" / "rbac.db"))

        client = TestClient(app)
        assert client.get("/api/commercial/ai/accelerators").status_code == 200
        assert client.get("/api/commercial/storage/status").status_code == 200
        assert client.post("/api/commercial/storage/backup").status_code == 200
        assert client.get("/api/commercial/watchdog/status").status_code == 200

        # Create RBAC auditor vs operator enforcement
        res = client.post(
            "/api/commercial/rbac/accounts",
            json={"username": "aud_u", "display_name": "审计员", "password": "AuditorPass123", "role": "auditor"},
        )
        assert res.status_code == 200
        aud_sess = client.post(
            "/api/commercial/rbac/login",
            json={"username": "aud_u", "password": "AuditorPass123"},
        ).json()["session_token"]

        denied = client.post(
            "/api/commercial/storage/cleanup",
            headers={"X-Admin-Session": aud_sess},
            json={},
        )
        assert denied.status_code == 403
        assert denied.json()["detail"] == "insufficient_role"

        # Verify license quota check against GET/POST /api/elevators
        lic_key = issue_license(customer_name="测试客户", max_elevators=1, expires_at="2099-12-31")
        assert client.post("/api/commercial/license/activate", json={"license_key": lic_key}).status_code == 200
        created = client.post(
            "/api/elevators",
            json={"name": "配额内电梯", "rtsp_url": "rtsp://127.0.0.1/test1"},
        )
        assert created.status_code == 200
        blocked = client.post(
            "/api/elevators",
            json={"name": "超配额电梯", "rtsp_url": "rtsp://127.0.0.1/test2"},
        )
        assert blocked.status_code == 403
        assert blocked.json()["detail"] == "license_elevator_quota_exceeded"
    finally:
        elevator_service.shutdown()
        alarm_service.stop()
        app.state.runtime = prev_runtime
        bind_fallback_runtime(prev_fallback)
        for key, value in prev_state.items():
            setattr(app.state, key, value)


def test_ebike_service_defaults_opt_in_and_filters_tiny_or_low_conf_coco(tmp_path: Path):
    from backend.core.ebike_detector import EBikeDetector, EBikeSettings

    svc = EBikeService(tmp_path)
    assert svc.get_settings().enabled is False
    disabled_res = svc.process_detections(
        "el-1",
        [{"class_id": 3, "label": "motorcycle", "confidence": 0.95}],
        now=10.0,
    )
    assert disabled_res["triggered"] is False
    assert disabled_res["reason"] == "disabled"

    det = EBikeDetector(EBikeSettings())
    tiny_and_low = [
        {"class_id": 1, "label": "bicycle", "confidence": 0.92, "box": {"x": 1, "y": 1, "width": 16, "height": 18}},
        {"class_id": 3, "label": "motorcycle", "confidence": 0.65, "box": {"x": 10, "y": 10, "width": 80, "height": 80}},
    ]
    for step in range(6):
        res = det.evaluate_detections("el-1", tiny_and_low, now=20.0 + step * 0.5)
        assert res["matched"] is False
        assert res["triggered"] is False
