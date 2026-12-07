"""Phase 3 end-to-end tests: camera discovery, fleet SLA/96333, ONNX model hot-update & escalation hooks."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType
from backend.services.camera_discovery_service import build_rtsp_templates, parse_ws_discovery_response
from backend.services.escalation_channel_service import (
    EscalationChannelService,
    process_overdue_alarm_escalations,
)
from backend.services.fleet_ops_service import FleetOpsService
from backend.services.model_hot_update_service import ModelHotUpdateService


def test_onvif_ws_discovery_xml_and_rtsp_templates():
    sample_xml = b"""<?xml version="1.0" encoding="utf-8"?>
    <e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope"
                xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery">
      <e:Body>
        <d:ProbeMatches>
          <d:ProbeMatch>
            <d:Scopes>onvif://www.onvif.org/name/HIKVISION_DS-IPC-K34H</d:Scopes>
            <d:XAddrs>http://192.168.1.88:8080/onvif/device_service</d:XAddrs>
          </d:ProbeMatch>
        </d:ProbeMatches>
      </e:Body>
    </e:Envelope>"""
    parsed = parse_ws_discovery_response(sample_xml, source_ip="192.168.1.88")
    assert parsed is not None
    assert parsed["ip"] == "192.168.1.88"
    assert parsed["onvif_port"] == 8080
    assert parsed["vendor"] == "hikvision"
    assert len(parsed["suggested_rtsp_templates"]) >= 2

    dahua = build_rtsp_templates("10.0.0.50", username="admin", password="pw", vendor="dahua", channel=2)
    assert dahua[0]["url"] == "rtsp://admin:pw@10.0.0.50:554/cam/realmonitor?channel=2&subtype=0"


def test_fleet_heartbeat_sla_csv_and_96333_compliance(tmp_path: Path):
    fleet = FleetOpsService(tmp_path)
    now = datetime(2026, 12, 7, 10, 0, 0)
    fleet.record_site_heartbeat(
        "site-a",
        {"hostname": "host-a", "active_monitors": 6, "memory": {"percent": 42.0}, "disk": {"used_percent": 55.0}},
        received_at=now - timedelta(seconds=30),
    )
    fleet.record_site_heartbeat(
        "site-b",
        {"hostname": "host-b", "active_monitors": 4, "memory": {"percent": 65.0}, "disk": {"used_percent": 78.0}},
        received_at=now - timedelta(seconds=1200),
    )
    overview = fleet.get_fleet_overview(now=now)
    assert overview["total_sites"] == 2
    assert overview["online_sites"] == 1
    assert overview["total_active_monitors"] == 10
    assert overview["worst_disk_used_percent"] == 78.0

    alarms = [
        Alarm(
            id="a-1",
            elevator_id="e-1",
            elevator_name="1号梯",
            alarm_type=AlarmType.TRAP,
            occurred_at=now - timedelta(minutes=10),
            resolved_at=now - timedelta(minutes=8),
            duration_seconds=120,
            level=AlarmLevel.EMERGENCY,
            status=AlarmStatus.RESOLVED,
        ),
        Alarm(
            id="a-2",
            elevator_id="e-1",
            elevator_name="1号梯",
            alarm_type=AlarmType.EBIKE,
            occurred_at=now - timedelta(minutes=2),
            level=AlarmLevel.CRITICAL,
            status=AlarmStatus.PENDING,
        ),
    ]
    sla = fleet.build_sla_report(alarms, [{"id": "e-1", "name": "1号梯"}], days=30, now=now)
    assert sla["total_alarms"] == 2
    assert sla["closed_alarms"] == 1
    assert sla["closure_rate_percent"] == 50.0
    assert sla["avg_response_seconds"] == 120.0
    assert sla["by_type"]["ebike"] == 1

    csv_bytes = fleet.export_sla_csv(sla)
    assert csv_bytes.startswith(b"\xef\xbb\xbf")
    assert "1号梯" in csv_bytes.decode("utf-8")

    ev96333 = fleet.build_96333_event(alarms[1].to_dict(), {"id": "e-1", "name": "1号梯", "building": "1栋"})
    assert ev96333["protocol"] == "CN-ELEVATOR-96333-V1"
    assert ev96333["event_code"] == "04_EBIKE_HAZARD"


def test_model_hot_update_sha256_and_rollback(tmp_path: Path):
    svc = ModelHotUpdateService(tmp_path, resource_root=ROOT)
    initial = svc.get_status()
    assert len(initial["slots"]) == 3

    payload = b"dummy-onnx-binary-header-v2"
    import hashlib

    digest = hashlib.sha256(payload).hexdigest()
    with pytest.raises(ValueError, match="sha256_mismatch"):
        svc.upload_model("ebike", "ebike_v2.onnx", payload, expected_sha256="0" * 64)

    res = svc.upload_model("ebike", "ebike_v2.onnx", payload, expected_sha256=digest)
    assert res["sha256"] == digest
    after_upload = next(item for item in svc.get_status()["slots"] if item["slot"] == "ebike")
    assert after_upload["source"] == "hot_updated"
    assert after_upload["can_rollback"] is True

    svc.rollback_model("ebike")
    after_rollback = next(item for item in svc.get_status()["slots"] if item["slot"] == "ebike")
    assert after_rollback["source"] == "bundled"


def test_overdue_alarm_escalation_triggers_once(tmp_path: Path):
    esc = EscalationChannelService(tmp_path)
    esc.update_config(
        {
            "enabled": True,
            "sms_enabled": True,
            "sms_webhook_url": "https://sms.example.local/send",
            "sms_api_key": "k_test",
            "default_recipients": ["13800138000"],
        }
    )

    now = datetime(2026, 12, 7, 10, 5, 0)
    old_alarm = Alarm(
        id="esc-1",
        elevator_id="e-1",
        elevator_name="东区1号梯",
        alarm_type=AlarmType.TRAP,
        occurred_at=now - timedelta(seconds=95),
        level=AlarmLevel.EMERGENCY,
        status=AlarmStatus.PENDING,
    )
    saved = []

    class _FakeRepo:
        def save(self, alarm):
            saved.append(alarm.id)

    class _FakeAlarmSvc:
        alarm_repository = _FakeRepo()

        def get_pending_alarms(self):
            return [old_alarm]

    sent_payloads = []

    class _Ok:
        status_code = 200

    first = process_overdue_alarm_escalations(
        _FakeAlarmSvc(),
        esc,
        overdue_seconds=60.0,
        now=now,
        http_post=lambda url, headers, json, timeout: (sent_payloads.append(json), _Ok())[1],
    )
    assert len(first) == 1
    assert old_alarm.extra_data.get("commercial_escalated_at")
    assert len(saved) == 1

    # Second pass must not duplicate escalation for the same alarm
    second = process_overdue_alarm_escalations(
        _FakeAlarmSvc(),
        esc,
        overdue_seconds=60.0,
        now=now + timedelta(seconds=30),
        http_post=lambda url, headers, json, timeout: (sent_payloads.append(json), _Ok())[1],
    )
    assert len(second) == 0


def test_phase3_commercial_api_routes(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ELEVATOR_MONITOR_ALLOW_OPEN_WRITE", "1")
    from backend.main import app
    from backend.models.config import SystemConfig
    from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_fallback_runtime
    from backend.services.admin_rbac_service import AdminRbacService
    from backend.services.alarm_service import AlarmService
    from backend.services.database import DatabaseService
    from backend.services.elevator_service import ElevatorService
    from backend.services.host_watchdog_service import HostWatchdogService

    db_path = tmp_path / "data" / "phase3.db"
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
    prev_fleet = getattr(app.state, "fleet_ops_service", None)
    prev_model = getattr(app.state, "model_hot_update_service", None)
    prev_watchdog = getattr(app.state, "host_watchdog_service", None)
    prev_rbac = getattr(app.state, "admin_rbac_service", None)
    prev_vault = getattr(app.state, "secret_vault", None)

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
        app.state.secret_vault = None
        app.state.fleet_ops_service = FleetOpsService(tmp_path)
        app.state.model_hot_update_service = ModelHotUpdateService(tmp_path, resource_root=ROOT)
        app.state.host_watchdog_service = HostWatchdogService(tmp_path)
        app.state.admin_rbac_service = AdminRbacService(str(tmp_path / "data" / "rbac.db"))

        client = TestClient(app)
        tpl = client.post(
            "/api/commercial/cameras/rtsp-templates",
            json={"ip": "192.168.10.21", "username": "admin", "password": "123", "vendor": "uniview"},
        )
        assert tpl.status_code == 200
        assert "media/video1" in tpl.json()["templates"][0]["url"]

        hb = client.post(
            "/api/commercial/fleet/heartbeat",
            json={"site_id": "site-demo", "telemetry": {"hostname": "edge-01", "active_monitors": 3}},
        )
        assert hb.status_code == 200
        ov = client.get("/api/commercial/fleet/overview")
        assert ov.status_code == 200
        assert ov.json()["total_sites"] == 1

        sla = client.get("/api/commercial/fleet/sla-report?days=30")
        assert sla.status_code == 200
        csv_res = client.get("/api/commercial/fleet/sla-report.csv?days=30")
        assert csv_res.status_code == 200
        assert "text/csv" in csv_res.headers.get("content-type", "")

        m_res = client.get("/api/commercial/models/status")
        assert m_res.status_code == 200
        assert len(m_res.json()["slots"]) == 3
    finally:
        elevator_service.shutdown()
        alarm_service.stop()
        app.state.runtime = prev_runtime
        bind_fallback_runtime(prev_fallback)
        app.state.fleet_ops_service = prev_fleet
        app.state.model_hot_update_service = prev_model
        app.state.host_watchdog_service = prev_watchdog
        app.state.admin_rbac_service = prev_rbac
        app.state.secret_vault = prev_vault


def test_rbac_with_project_isolation_watchdog_mask_ebike_cooldown_and_model_fallback(tmp_path: Path):
    from backend.core.ebike_detector import EBikeDetector, EBikeSettings
    from backend.main import app
    from backend.models.alarm import Alarm, AlarmType
    from backend.models.config import SystemConfig
    from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_fallback_runtime
    from backend.services.admin_rbac_service import AdminRbacService
    from backend.services.alarm_service import AlarmService
    from backend.services.database import DatabaseService
    from backend.services.elevator_service import ElevatorService
    from backend.services.host_watchdog_service import HostWatchdogService

    # 1. Verify EBikeDetector triggers on tiny monotonic ts and respects custom class_ids
    det = EBikeDetector(EBikeSettings(min_confirm_frames=2, cooldown_seconds=60.0))
    assert det.evaluate_detections("e-1", [{"class_id": 3, "label": "motorcycle", "confidence": 0.9}], now=2.0)["triggered"] is False
    res_second = det.evaluate_detections("e-1", [{"class_id": 3, "label": "motorcycle", "confidence": 0.9}], now=3.0)
    assert res_second["triggered"] is True
    det_custom = EBikeDetector(EBikeSettings(min_confirm_frames=1, class_ids=(99,)))
    assert det_custom.evaluate_detections("e-2", [{"class_id": 3, "label": "motorcycle", "confidence": 0.9}], now=5.0)["matched"] is False
    assert Alarm(id="x", elevator_id="e", elevator_name="E", alarm_type=AlarmType.EBIKE).get_display_type() == "电动车入梯"

    # 2. Verify HostWatchdogService encrypts secret_token, preserves on "***", survives decrypt errors, and fires immediately
    wd = HostWatchdogService(tmp_path)
    wd.update_config({"enabled": True, "heartbeat_url": "http://127.0.0.1:9999/hb", "secret_token": "wd_top_secret"})
    disk_raw = wd.config_path.read_text(encoding="utf-8")
    assert "wd_top_secret" not in disk_raw
    assert "enc:v1:" in disk_raw
    wd.update_config({"enabled": False, "secret_token": "***"})
    assert wd.get_config().secret_token == "wd_top_secret"
    wd.update_config({"enabled": False, "secret_token": ""})
    assert wd.get_config().secret_token == "wd_top_secret"
    sent_calls = []

    class _OkResp:
        status_code = 200

    wd.update_config({"enabled": True})
    hb_out = wd.maybe_send_heartbeat(
        active_monitors=2,
        http_post=lambda url, headers, json, timeout: (sent_calls.append(headers), _OkResp())[1],
    )
    assert isinstance(hb_out, dict) and hb_out["sent"] is True
    assert sent_calls[0]["Authorization"] == "Bearer wd_top_secret"

    # Decrypt error resilience
    wd_corrupt = HostWatchdogService(tmp_path / "corrupt")
    wd_corrupt.config_path.parent.mkdir(parents=True, exist_ok=True)
    wd_corrupt.config_path.write_text('{"enabled": true, "secret_token": "enc:v1:bad.data.mac"}', encoding="utf-8")
    assert wd_corrupt.get_config().secret_token == ""

    # 3. Verify ModelHotUpdateService falls back cleanly to bundled path with cleared updated_at if custom file is deleted
    model_svc = ModelHotUpdateService(tmp_path, resource_root=ROOT)
    up = model_svc.upload_model("ebike", "custom.onnx", b"ONNX-TEST-BYTES")
    Path(up["path"]).unlink()
    ebike_slot = next(s for s in model_svc.get_status()["slots"] if s["slot"] == "ebike")
    assert ebike_slot["source"] == "bundled"
    assert ebike_slot["can_rollback"] is False
    assert ebike_slot["updated_at"] == ""

    # 4. Verify CSV formula sanitization and RTSP authority injection guard
    csv_text = FleetOpsService.export_sla_csv(
        {"window_days": 30, "elevators": [{"elevator_id": "=1+1", "elevator_name": "@SUM(A1)", "total_alarms": 1, "closed_alarms": 1}]}
    ).decode("utf-8-sig")
    assert "'=1+1" in csv_text
    assert "'@SUM(A1)" in csv_text
    assert "@192.168" not in build_rtsp_templates("bad@evil.com/path")[0]["url"].split("@", 1)[1]

    # 5. Verify ProjectAccessGuard + RBAC Bearer routes + invalid token rejection under project isolation
    db_path = tmp_path / "data" / "isolated.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_service = DatabaseService(str(db_path))
    db_service.project_access.create_project("试点小区", actor="owner")
    db_service.project_access.create_user("emp_z3", "张三", "EmployeePass1234", False, "owner")
    assert db_service.project_access.isolation_enabled() is True

    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="owner-master-token",
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
    )
    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)

    prev_runtime = getattr(app.state, "runtime", None)
    prev_fallback = get_fallback_runtime()
    prev_rbac = getattr(app.state, "admin_rbac_service", None)
    prev_wd = getattr(app.state, "host_watchdog_service", None)
    prev_fleet = getattr(app.state, "fleet_ops_service", None)
    prev_vault = getattr(app.state, "secret_vault", None)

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
        rbac_svc = AdminRbacService(str(db_path))
        rbac_svc.create_account(username="chief", display_name="主管", password="ChiefPass1234", role="super_admin")
        rbac_svc.create_account(username="viewer_adm", display_name="审计", password="ViewerPass1234", role="auditor")
        app.state.secret_vault = None
        app.state.admin_rbac_service = rbac_svc
        app.state.host_watchdog_service = wd
        app.state.fleet_ops_service = FleetOpsService(tmp_path)

        client = TestClient(app)
        chief_login = client.post("/api/commercial/rbac/login", json={"username": "chief", "password": "ChiefPass1234"})
        assert chief_login.status_code == 200
        chief_tok = chief_login.json()["session_token"]

        aud_login = client.post("/api/commercial/rbac/login", json={"username": "viewer_adm", "password": "ViewerPass1234"})
        assert aud_login.status_code == 200
        aud_tok = aud_login.json()["session_token"]

        # Bearer /rbac/me works cleanly
        me_bearer = client.get("/api/commercial/rbac/me", headers={"Authorization": f"Bearer {chief_tok}"})
        assert me_bearer.status_code == 200 and me_bearer.json()["authenticated"] is True

        st = client.get("/api/auth/status", headers={"X-Admin-Session": chief_tok})
        assert st.status_code == 200
        assert st.json()["role"] == "super_admin"
        assert st.json()["username"] == "chief"
        assert st.json()["write_access"] is True

        # super_admin write must pass both ProjectAccessGuard CSRF and endpoint RBAC
        wd_put = client.put(
            "/api/commercial/watchdog/config",
            headers={"X-Admin-Session": chief_tok},
            json={"enabled": True, "secret_token": "***"},
        )
        assert wd_put.status_code == 200
        assert wd_put.json()["secret_token"] == "***"
        assert wd.get_config().secret_token == "wd_top_secret"

        # Invalid admin session must not silently fall back even if X-Operator-Token is sent
        bad_sess = client.put(
            "/api/commercial/watchdog/config",
            headers={"X-Admin-Session": "expired-bogus", "X-Operator-Token": "owner-master-token"},
            json={"enabled": False},
        )
        assert bad_sess.status_code == 401
        assert bad_sess.json()["detail"] == "invalid_admin_session"

        # Fleet heartbeat requires strict Bearer token when configured
        bad_hb = client.post("/api/commercial/fleet/heartbeat", json={"site_id": "s1", "telemetry": {}})
        assert bad_hb.status_code == 401
        raw_hb = client.post(
            "/api/commercial/fleet/heartbeat",
            headers={"Authorization": "wd_top_secret"},
            json={"site_id": "s1", "telemetry": {}},
        )
        assert raw_hb.status_code == 401
        ok_hb = client.post(
            "/api/commercial/fleet/heartbeat",
            headers={"Authorization": "Bearer wd_top_secret"},
            json={"site_id": "s1", "telemetry": {"active_monitors": 1}},
        )
        assert ok_hb.status_code == 200

        # auditor gets 403 insufficient_role rather than ProjectAccessGuard 401/CSRF block
        aud_write = client.put(
            "/api/commercial/watchdog/config",
            headers={"X-Admin-Session": aud_tok},
            json={"enabled": False},
        )
        assert aud_write.status_code == 403
        assert aud_write.json()["detail"] == "insufficient_role"

        # Bearer /rbac/logout revokes session cleanly; isolated guard denies revoked session and auth/status reports false
        out = client.post("/api/commercial/rbac/logout", headers={"Authorization": f"Bearer {chief_tok}"})
        assert out.status_code == 200
        assert client.get("/api/commercial/rbac/me", headers={"Authorization": f"Bearer {chief_tok}"}).status_code == 401
        revoked_st = client.get("/api/auth/status", headers={"Authorization": f"Bearer {chief_tok}"})
        assert revoked_st.status_code == 200 and revoked_st.json()["authenticated"] is False

        # check_alarm_exists detects active/handling EBIKE alarms cleanly
        eb_el = elevator_service.create_elevator(name="电瓶车检测梯", rtsp_url="rtsp://127.0.0.1/eb1")
        eb_alarm = alarm_service.create_ebike_alarm(eb_el, description="检测到电瓶车")
        assert alarm_service.check_alarm_exists(eb_el.id, AlarmType.EBIKE) is True
        alarm_service.start_handle(eb_alarm.id, handler="chief", note="处理中")
        assert alarm_service.check_alarm_exists(eb_el.id, AlarmType.EBIKE) is True
        assert len(elevator_service.get_all_status()) >= 1
    finally:
        elevator_service.shutdown()
        alarm_service.stop()
        app.state.runtime = prev_runtime
        bind_fallback_runtime(prev_fallback)
        app.state.admin_rbac_service = prev_rbac
        app.state.host_watchdog_service = prev_wd
        app.state.fleet_ops_service = prev_fleet
        app.state.secret_vault = prev_vault
