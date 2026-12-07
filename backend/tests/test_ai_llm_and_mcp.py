"""Tests for AI LLM API integration and Direction-A MCP Server."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.api import config as config_api
from backend.core.ebike_detector import EBikeService
from backend.main import app
from backend.models.alarm import Alarm, AlarmLevel, AlarmStatus, AlarmType
from backend.models.config import SystemConfig
from backend.models.elevator import Elevator, ElevatorCalibration
from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_fallback_runtime
from backend.services.admin_rbac_service import AdminRbacService
from backend.services.ai_auto_config_service import _agent_tool_schemas, _execute_agent_tool
from backend.services.ai_llm_service import AiLlmService
from backend.services.alarm_service import AlarmService
from backend.services.database import DatabaseService
from backend.services.elevator_service import ElevatorService
from backend.services.fleet_ops_service import FleetOpsService
from backend.services.license_service import LicenseService
from backend.services.mcp_server_service import MCP_TOOL_CATALOG, McpServerService, redact_stream_url
from backend.services.storage_maintenance_service import StorageMaintenanceService
from backend.utils.secret_vault import SecretVault


def _build_mock_transport(captured: list[dict], *, reply_text: str = "OK", status_code: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(
            {
                "url": str(request.url),
                "headers": dict(request.headers),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        if status_code >= 400:
            return httpx.Response(status_code, json={"error": {"message": "upstream_error"}})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-test",
                "model": captured[-1]["body"].get("model", "deepseek-chat"),
                "choices": [{"message": {"role": "assistant", "content": reply_text}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
            },
        )

    return httpx.MockTransport(handler)


def test_ai_llm_service_vault_test_assistant_and_vision_guard(tmp_path: Path):
    captured: list[dict] = []
    vault = SecretVault(tmp_path)
    svc = AiLlmService(
        tmp_path,
        vault=vault,
        transport=_build_mock_transport(captured, reply_text="巡检正常：暂无滞留告警"),
    )

    masked = svc.update_config(
        {
            "enabled": True,
            "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1/",
            "api_key": "sk-secret-99887766",
            "model": "deepseek-chat",
            "vision_model": "qwen-vl-plus",
        }
    )
    assert masked["api_key_configured"] is True
    assert masked["api_key"] != "sk-secret-99887766"
    assert "***" in masked["api_key"]

    raw_file = (tmp_path / "data" / "ai_llm_config.json").read_text(encoding="utf-8")
    assert "sk-secret-99887766" not in raw_file
    assert "enc:v1:" in raw_file

    # Masked placeholder must not overwrite stored secret
    svc.update_config({"api_key": masked["api_key"], "temperature": 0.3})
    assert svc.get_config(decrypt_secrets=True)["api_key"] == "sk-secret-99887766"

    # Invalid URL rejected
    with pytest.raises(ValueError, match="invalid_base_url"):
        svc.update_config({"base_url": "ftp://bad.example.com"})

    test_res = svc.test_connection()
    assert test_res["ok"] is True
    assert captured[-1]["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert captured[-1]["headers"]["authorization"] == "Bearer sk-secret-99887766"

    chat_res = svc.ask_ops_assistant("现在电梯运行情况如何？", context_snapshot={"elevators": {"total": 3}})
    assert chat_res["ok"] is True
    assert "巡检正常" in chat_res["content"]

    # Local snapshot inside runtime_root attaches base64 image; outside runtime_root is blocked
    img_path = tmp_path / "logs" / "alarms" / "snap.jpg"
    img_path.parent.mkdir(parents=True)
    img_path.write_bytes(b"\xff\xd8\xff\xe0dummy-jpeg")
    v_res = svc.analyze_alarm_snapshot({"id": "a1", "alarm_type": "trap"}, image_path=img_path)
    assert v_res["ok"] is True
    assert v_res["used_snapshot"] is True
    assert captured[-1]["body"]["model"] == "qwen-vl-plus"

    outside = tmp_path.parent / "outside.jpg"
    outside.write_bytes(b"123")
    try:
        blocked_res = svc.analyze_alarm_snapshot({"id": "a1"}, image_path=outside)
        assert blocked_res["used_snapshot"] is False
        assert blocked_res["snapshot_note"] == "image_outside_runtime_root"
    finally:
        if outside.exists():
            outside.unlink()


def test_mcp_server_streamable_http_auth_tools_and_isolation(tmp_path: Path):
    assert redact_stream_url("rtsp://admin:SuperPass123@192.168.1.10:554/ch1") == "rtsp://***@192.168.1.10:554/ch1"

    captured: list[dict] = []
    db_path = tmp_path / "data" / "test_mcp.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="op-secret-xyz",
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
    )
    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)

    # Seed elevator and alarm (with RTSP credentials that must be redacted)
    elev = Elevator(
        id="elev-mcp-1",
        name="1号客梯",
        building="A栋",
        location="大堂东",
        rtsp_url="rtsp://camuser:CamPass888@10.0.0.15:554/stream1",
    )
    elevator_service.elevator_repository.save(elev)
    elevator_service._load_elevators()
    alarm = Alarm(
        id="alarm-mcp-1",
        elevator_id="elev-mcp-1",
        elevator_name="1号客梯",
        alarm_type=AlarmType.TRAP,
        level=AlarmLevel.EMERGENCY,
        status=AlarmStatus.PENDING,
        description="轿厢困人预警",
    )
    alarm_service.alarm_repository.save(alarm)

    prev_runtime = getattr(app.state, "runtime", None)
    prev_fallback = get_fallback_runtime()
    prev_config_path = config_api.CONFIG_PATH
    state_keys = (
        "storage_maintenance_service",
        "ebike_service",
        "license_service",
        "fleet_ops_service",
        "admin_rbac_service",
        "secret_vault",
        "ai_llm_service",
        "mcp_server_service",
    )
    prev_state = {k: getattr(app.state, k, None) for k in state_keys}
    isolated_config_path = tmp_path / "config" / "system.json"
    setattr(system_config, "_config_path", isolated_config_path)

    isolated_runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        runtime_root=tmp_path,
        resource_root=ROOT,
        config_path=isolated_config_path,
        work_order_service=elevator_service.work_order_service,
    )

    try:
        bind_runtime(app, isolated_runtime)
        bind_fallback_runtime(isolated_runtime)
        vault = SecretVault(tmp_path)
        app.state.secret_vault = vault
        app.state.storage_maintenance_service = StorageMaintenanceService(tmp_path, db_path=db_path)
        app.state.ebike_service = EBikeService(tmp_path)
        app.state.license_service = LicenseService(tmp_path)
        app.state.fleet_ops_service = FleetOpsService(tmp_path)
        app.state.admin_rbac_service = AdminRbacService(str(tmp_path / "data" / "rbac.db"))
        app.state.ai_llm_service = AiLlmService(
            tmp_path,
            vault=vault,
            transport=_build_mock_transport(captured, reply_text="1. 高风险困人告警 2. 非误报 3. 立即对讲并派单"),
        )
        app.state.mcp_server_service = McpServerService(tmp_path, vault=vault)

        client = TestClient(app)
        admin_headers = {"X-Operator-Token": "op-secret-xyz"}

        # Admin endpoints reject unauthenticated callers
        assert client.get("/api/mcp/config").status_code == 401
        assert client.get("/api/ai/llm/config").status_code == 401

        # /api/mcp is disabled by default -> 503
        disabled_res = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert disabled_res.status_code == 503
        assert client.get("/api/mcp").status_code == 405

        # Configure LLM & enable MCP via admin API
        assert client.put(
            "/api/ai/llm/config",
            headers=admin_headers,
            json={
                "enabled": True,
                "provider": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-live-ai",
                "model": "deepseek-chat",
            },
        ).status_code == 200

        cfg_res = client.put(
            "/api/mcp/config",
            headers=admin_headers,
            json={"enabled": True, "auth_mode": "mcp_token", "allow_write_tools": False},
        )
        assert cfg_res.status_code == 200

        rot_res = client.post("/api/mcp/token/rotate", headers=admin_headers)
        assert rot_res.status_code == 200
        mcp_token = rot_res.json()["token"]
        assert mcp_token.startswith("emcp_")

        # Wrong / missing MCP token rejected
        assert client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).status_code == 401
        assert (
            client.post(
                "/api/mcp",
                headers={"Authorization": "Bearer wrong-token"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            ).status_code
            == 401
        )

        # Turn ON project isolation too — /api/mcp with MCP token must still work while /api/elevators stays isolated
        with db_service.project_access.db._get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO access_settings(key, value) VALUES ('isolation_enabled', '1')")
        db_service.project_access._isolation = True
        assert client.get("/api/elevators").status_code == 401

        mcp_headers = {"Authorization": f"Bearer {mcp_token}"}
        init_res = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-03-26", "clientInfo": {"name": "pytest"}},
            },
        )
        assert init_res.status_code == 200
        assert init_res.json()["result"]["protocolVersion"] == "2025-03-26"
        assert "mcp-session-id" in {k.lower(): v for k, v in init_res.headers.items()}

        notif_res = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert notif_res.status_code == 202

        # tools/list hides write tools while allow_write_tools=False
        tools_res = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        tool_names = [t["name"] for t in tools_res.json()["result"]["tools"]]
        assert "list_elevators" in tool_names
        assert "handle_alarm" not in tool_names

        # Read-only tool redacts RTSP credentials
        elev_call = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "list_elevators", "arguments": {"project": "A栋"}},
            },
        )
        assert elev_call.status_code == 200
        elev_data = elev_call.json()["result"]["structuredContent"]
        assert elev_data["count"] == 1
        assert "CamPass888" not in json.dumps(elev_data)
        assert "rtsp://***@10.0.0.15:554/stream1" == elev_data["elevators"][0]["rtsp_url"]

        # Calling write tool while disabled fails cleanly (-32602)
        denied_write = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "handle_alarm", "arguments": {"alarm_id": "alarm-mcp-1", "action": "resolve"}},
            },
        )
        assert denied_write.json()["error"]["code"] == -32602

        # Enable write tools via admin and verify handle_alarm succeeds
        assert client.put(
            "/api/mcp/config",
            headers=admin_headers,
            json={"allow_write_tools": True},
        ).status_code == 200
        ok_write = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "handle_alarm",
                    "arguments": {"alarm_id": "alarm-mcp-1", "action": "resolve", "handler": "值班AI", "note": "已远程确认"},
                },
            },
        )
        assert ok_write.status_code == 200
        assert ok_write.json()["result"]["structuredContent"]["ok"] is True
        assert alarm_service.get_alarm("alarm-mcp-1").status == AlarmStatus.RESOLVED

        # AI alarm analysis tool & admin ops assistant endpoint both work
        ai_alarm_call = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "ai_analyze_alarm", "arguments": {"alarm_id": "alarm-mcp-1"}},
            },
        )
        assert ai_alarm_call.status_code == 200
        assert "高风险" in ai_alarm_call.json()["result"]["structuredContent"]["content"]

        # Resources list/read
        res_read = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 7,
                "method": "resources/read",
                "params": {"uri": "elevator://system/overview"},
            },
        )
        assert res_read.status_code == 200
        overview_text = res_read.json()["result"]["contents"][0]["text"]
        assert "elevators" in json.loads(overview_text)

        # In-process admin MCP self-test & live assistant chat
        self_test = client.post("/api/mcp/self-test", headers=admin_headers)
        assert self_test.status_code == 200
        assert self_test.json()["ok"] is True

        assistant_res = client.post(
            "/api/ai/assistant/chat",
            headers=admin_headers,
            json={"question": "请汇总当前平台电梯状态", "include_live_context": True},
        )
        assert assistant_res.status_code == 200
        assert assistant_res.json()["ok"] is True

        # Verify rate limiting returns 429
        assert client.put(
            "/api/mcp/config",
            headers=admin_headers,
            json={"max_requests_per_minute": 5},
        ).status_code == 200
        app.state.mcp_server_service._rate_buckets.clear()
        statuses = [
            client.post("/api/mcp", headers=mcp_headers, json={"jsonrpc": "2.0", "id": idx, "method": "ping"}).status_code
            for idx in range(6)
        ]
        assert statuses[:5] == [200, 200, 200, 200, 200]
        assert statuses[5] == 429

        # Reset rate limit before calling new MCP auto-provision tool
        app.state.mcp_server_service._rate_buckets.clear()
        assert client.put(
            "/api/mcp/config",
            headers=admin_headers,
            json={"max_requests_per_minute": 60},
        ).status_code == 200
        mcp_prov = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "auto_provision_elevator",
                    "arguments": {
                        "name": "MCP全自动接入梯",
                        "building": "B栋",
                        "assignee_name": "赵工",
                        "auto_roi": True,
                        "start_monitor": False,
                    },
                },
            },
        )
        assert mcp_prov.status_code == 200
        prov_data = mcp_prov.json()["result"]["structuredContent"]
        assert prov_data["ok"] is True
        assert len(prov_data["rois"]) >= 3
    finally:
        elevator_service.shutdown()
        alarm_service.stop()
        app.state.runtime = prev_runtime
        bind_fallback_runtime(prev_fallback)
        config_api.CONFIG_PATH = prev_config_path
        config_api.set_auth_config(prev_fallback.system_config if prev_fallback else None)
        for key, value in prev_state.items():
            setattr(app.state, key, value)


def test_ai_autonomous_config_agent_auto_roi_and_provision(tmp_path: Path):
    import numpy as np
    from backend.services.license_service import issue_license

    captured_requests: list[dict] = []
    call_counter = {"n": 0}

    def agent_handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append(body)
        call_counter["n"] += 1
        model_name = body.get("model", "deepseek-chat")
        # Vision auto-roi test call
        msgs = body.get("messages") or []
        if any(isinstance(m.get("content"), list) for m in msgs):
            return httpx.Response(
                200,
                json={
                    "model": model_name,
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": json.dumps(
                                    {
                                        "door": {"x1": 400, "y1": 150, "x2": 600, "y2": 880},
                                        "detection": {"x1": 150, "y1": 100, "x2": 850, "y2": 920},
                                        "doorway": {"x1": 320, "y1": 650, "x2": 680, "y2": 940},
                                        "floor_display": {"x1": 720, "y1": 50, "x2": 900, "y2": 180},
                                    }
                                ),
                            }
                        }
                    ],
                },
            )

        # Agent turn 1: call auto_provision_elevator with secret RTSP URL to verify redaction
        if body.get("tools") and not any(m.get("role") == "tool" for m in msgs):
            return httpx.Response(
                200,
                json={
                    "model": model_name,
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_prov_1",
                                        "type": "function",
                                        "function": {
                                            "name": "auto_provision_elevator",
                                            "arguments": json.dumps(
                                                {
                                                    "name": "3栋1号AI电梯",
                                                    "rtsp_url": "rtsp://admin:TopSecret99@192.168.10.22:554/ch1",
                                                    "building": "3栋",
                                                    "location": "负一楼",
                                                    "assignee_name": "陈师傅",
                                                    "assignee_phone": "13900139000",
                                                    "auto_roi": True,
                                                    "start_monitor": False,
                                                    "door_block_time": 45,
                                                }
                                            ),
                                        },
                                    }
                                ],
                            }
                        }
                    ],
                },
            )

        return httpx.Response(
            200,
            json={
                "model": model_name,
                "choices": [{"message": {"role": "assistant", "content": "已自动添加「3栋1号AI电梯」、绑定陈师傅并完成ROI绘制。"}}],
            },
        )

    db_path = tmp_path / "data" / "agent.db"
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
    prev_config_path = config_api.CONFIG_PATH
    state_keys = ("secret_vault", "ai_llm_service", "mcp_server_service", "license_service")
    prev_state = {k: getattr(app.state, k, None) for k in state_keys}
    isolated_config_path = tmp_path / "config" / "system.json"
    setattr(system_config, "_config_path", isolated_config_path)

    isolated_runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        runtime_root=tmp_path,
        resource_root=ROOT,
        config_path=isolated_config_path,
        work_order_service=elevator_service.work_order_service,
    )

    try:
        bind_runtime(app, isolated_runtime)
        bind_fallback_runtime(isolated_runtime)
        vault = SecretVault(tmp_path)
        app.state.secret_vault = vault
        app.state.license_service = LicenseService(tmp_path)
        app.state.ai_llm_service = AiLlmService(
            tmp_path,
            vault=vault,
            transport=httpx.MockTransport(agent_handler),
        )
        app.state.ai_llm_service.update_config(
            {
                "enabled": True,
                "provider": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-agent",
                "model": "deepseek-chat",
                "vision_model": "qwen-vl-plus",
            }
        )
        app.state.mcp_server_service = McpServerService(tmp_path, vault=vault)

        client = TestClient(app)

        # 1. Autonomous agent in 'auto' mode executes multi-step configuration
        agent_res = client.post(
            "/api/ai/agent/execute",
            json={"instruction": "添加3栋1号AI电梯并自动画ROI", "mode": "auto"},
        )
        assert agent_res.status_code == 200
        agent_data = agent_res.json()
        assert agent_data["ok"] is True
        assert agent_data["steps_executed"] == 1
        assert agent_data["actions_taken"][0]["tool"] == "auto_provision_elevator"
        assert "TopSecret99" not in json.dumps(agent_data)

        created_list = [e for e in elevator_service.get_all_elevators() if e.name == "3栋1号AI电梯"]
        assert len(created_list) == 1
        elev = created_list[0]
        assert elev.config.door_block_time == 45
        assert len(elev.rois) >= 3
        assert elev.assignee_id

        # Tool response fed back to LLM must also redact RTSP password
        tool_turn_msgs = [m for m in captured_requests[-1]["messages"] if m.get("role") == "tool"]
        assert tool_turn_msgs and "TopSecret99" not in tool_turn_msgs[0]["content"]

        # 2. Plan mode only exposes read-only tools to the LLM
        plan_res = client.post(
            "/api/ai/agent/execute",
            json={"instruction": "盘点现状并给出建议", "mode": "plan"},
        )
        assert plan_res.status_code == 200
        last_tools = [t["function"]["name"] for t in (captured_requests[-1].get("tools") or [])]
        assert "list_elevators" in last_tools
        assert "create_elevator" not in last_tools

        # 3. Vision LLM Auto-ROI using a live synthetic monitor frame
        synth_frame = np.full((480, 640, 3), 40, dtype=np.uint8)
        synth_frame[:, 358:364, :] = 240  # Strong vertical seam around x=360

        class _FakeMonitor:
            def get_latest_frame(self, include_stale=False):
                return synth_frame

        elevator_service._monitors[elev.id] = _FakeMonitor()
        vision_roi_res = client.post(
            f"/api/ai/elevators/{elev.id}/auto-roi",
            json={"apply": True, "use_llm_vision": True},
        )
        assert vision_roi_res.status_code == 200
        assert vision_roi_res.json()["source"] == "vision_llm"
        assert len(elevator_service.get_elevator(elev.id).rois) == 4

        # 4. OpenCV seam-analysis Auto-ROI when Vision LLM is skipped
        cv_roi_res = client.post(
            f"/api/ai/elevators/{elev.id}/auto-roi",
            json={"apply": True, "use_llm_vision": False},
        )
        assert cv_roi_res.status_code == 200
        cv_data = cv_roi_res.json()
        assert cv_data["source"] == "opencv_seam_analysis"
        door_roi = next(r for r in cv_data["rois"] if r["type"] == "door")
        assert door_roi["x"] <= 360 <= (door_roi["x"] + door_roi["width"])
        elevator_service._monitors.pop(elev.id, None)

        # 5. Direct turnkey /api/ai/auto-provision + license quota enforcement
        lic_key = issue_license(customer_name="QuotaTest", max_elevators=1, expires_at="2099-12-31")
        app.state.license_service.activate_license(lic_key)
        quota_res = client.post(
            "/api/ai/auto-provision",
            json={"name": "超配额AI电梯", "auto_roi": True, "start_monitor": False},
        )
        assert quota_res.status_code == 403
        assert quota_res.json()["detail"] == "license_elevator_quota_exceeded"
    finally:
        elevator_service._monitors.clear()
        elevator_service.shutdown()
        alarm_service.stop()
        app.state.runtime = prev_runtime
        bind_fallback_runtime(prev_fallback)
        config_api.CONFIG_PATH = prev_config_path
        config_api.set_auth_config(prev_fallback.system_config if prev_fallback else None)
        for key, value in prev_state.items():
            setattr(app.state, key, value)


def test_mcp_and_ai_agent_bidirectional_parity_and_visual_roi(tmp_path: Path):
    import cv2
    import numpy as np

    from backend.api.ai_mcp import router as ai_mcp_router

    # 1. Verify route deduplication and toolset parity
    route_paths = [getattr(r, "path", "") for r in ai_mcp_router.routes]
    for path in ("/api/ai/agent/execute", "/api/ai/elevators/{elevator_id}/auto-roi", "/api/ai/auto-provision"):
        assert route_paths.count(path) == 1

    mcp_names = {item["name"] for item in MCP_TOOL_CATALOG}
    agent_names = {item["function"]["name"] for item in _agent_tool_schemas(allow_mutations=True)}
    # Normalize the one intentional alias (`update_elevator_rois_and_config` <-> `update_elevator_config`)
    normalized_mcp = {( "update_elevator_config" if n == "update_elevator_rois_and_config" else n ) for n in mcp_names}
    assert normalized_mcp == agent_names

    mcp_read_names = {item["name"] for item in MCP_TOOL_CATALOG if item.get("read_only")}
    agent_read_names = {item["function"]["name"] for item in _agent_tool_schemas(allow_mutations=False)}
    assert mcp_read_names == agent_read_names

    # 2. Setup isolated runtime
    db_path = tmp_path / "data" / "parity.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    system_config = SystemConfig(
        db_path=str(db_path),
        auth_enabled=True,
        operator_token="op-parity-secret",
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
    )
    elevator_service = ElevatorService(db_service, alarm_service, system_config=system_config)

    elev = Elevator(
        id="elev-parity-1",
        name="对齐测试梯",
        building="C栋",
        location="西侧厅",
        rtsp_url="rtsp://admin:Pass99@10.1.2.3:554/stream1",
        last_calibration=ElevatorCalibration(
            door_baseline_required=True,
            door_baseline_status="pending",
            door_baseline_pending_items=["door_roi"],
        ),
    )
    elevator_service.elevator_repository.save(elev)
    elevator_service._load_elevators()

    alarm = Alarm(
        id="alarm-parity-1",
        elevator_id="elev-parity-1",
        elevator_name="对齐测试梯",
        alarm_type=AlarmType.DOOR_BLOCK,
        level=AlarmLevel.WARNING,
        status=AlarmStatus.PENDING,
        description="长时间挡门测试告警",
    )
    alarm_service.alarm_repository.save(alarm)
    wo = elevator_service.work_order_service.create_work_order(alarm)

    prev_runtime = getattr(app.state, "runtime", None)
    prev_fallback = get_fallback_runtime()
    prev_config_path = config_api.CONFIG_PATH
    state_keys = (
        "storage_maintenance_service",
        "license_service",
        "fleet_ops_service",
        "secret_vault",
        "ai_llm_service",
        "mcp_server_service",
    )
    prev_state = {k: getattr(app.state, k, None) for k in state_keys}
    isolated_config_path = tmp_path / "config" / "system.json"
    setattr(system_config, "_config_path", isolated_config_path)

    isolated_runtime = RuntimeContext(
        system_config=system_config,
        db_service=db_service,
        alarm_service=alarm_service,
        elevator_service=elevator_service,
        runtime_root=tmp_path,
        resource_root=ROOT,
        config_path=isolated_config_path,
        work_order_service=elevator_service.work_order_service,
    )

    try:
        bind_runtime(app, isolated_runtime)
        bind_fallback_runtime(isolated_runtime)
        vault = SecretVault(tmp_path)
        app.state.secret_vault = vault
        app.state.storage_maintenance_service = StorageMaintenanceService(tmp_path, db_path=db_path)
        app.state.license_service = LicenseService(tmp_path)
        app.state.fleet_ops_service = FleetOpsService(tmp_path)
        app.state.ai_llm_service = AiLlmService(tmp_path, vault=vault, transport=_build_mock_transport([]))
        app.state.mcp_server_service = McpServerService(tmp_path, vault=vault)

        client = TestClient(app)
        admin_headers = {"X-Operator-Token": "op-parity-secret"}

        assert client.put(
            "/api/mcp/config",
            headers=admin_headers,
            json={"enabled": True, "auth_mode": "mcp_token", "allow_write_tools": False},
        ).status_code == 200
        mcp_token = client.post("/api/mcp/token/rotate", headers=admin_headers).json()["token"]
        mcp_headers = {"Authorization": f"Bearer {mcp_token}"}

        # 3. Read-only mode blocks confirm_door_baseline & update_system_settings (-32602)
        for blocked_name, blocked_args in (
            ("confirm_door_baseline", {"elevator_id": elev.id}),
            ("update_system_settings", {"alarm_cooldown": 90}),
        ):
            denied = client.post(
                "/api/mcp",
                headers=mcp_headers,
                json={"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": blocked_name, "arguments": blocked_args}},
            )
            assert denied.json()["error"]["code"] == -32602

        # 4. Inject synthetic camera frame & verify get_elevator_snapshot returns native MCP image content block
        synth_frame = np.full((480, 640, 3), 36, dtype=np.uint8)
        synth_frame[:, 316:324, :] = 245

        class _FakeMonitor:
            def get_latest_frame(self, include_stale=False):
                return synth_frame

        elevator_service._monitors[elev.id] = _FakeMonitor()

        snap_res = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {"name": "get_elevator_snapshot", "arguments": {"elevator_id": elev.id}},
            },
        )
        assert snap_res.status_code == 200
        snap_payload = snap_res.json()["result"]
        assert snap_payload["isError"] is False
        assert "_mcp_images" not in snap_payload["structuredContent"]
        assert snap_payload["structuredContent"]["has_frame"] is True
        assert snap_payload["structuredContent"]["frame_size"] == {"width": 640, "height": 480}
        image_blocks = [c for c in snap_payload["content"] if c.get("type") == "image"]
        assert len(image_blocks) == 1
        assert image_blocks[0]["mimeType"] == "image/jpeg"
        decoded = cv2.imdecode(np.frombuffer(base64.b64decode(image_blocks[0]["data"]), dtype=np.uint8), cv2.IMREAD_COLOR)
        assert decoded is not None and decoded.shape[:2] == (480, 640)

        # 5. Enable MCP write tools & verify ROI draw, update_elevator_rois_and_config, overlay snapshot, baseline, settings
        assert client.put("/api/mcp/config", headers=admin_headers, json={"allow_write_tools": True}).status_code == 200

        auto_roi_call = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 12,
                "method": "tools/call",
                "params": {
                    "name": "auto_draw_elevator_rois",
                    "arguments": {"elevator_id": elev.id, "apply": True, "use_llm_vision": False},
                },
            },
        )
        assert auto_roi_call.status_code == 200
        auto_roi_data = auto_roi_call.json()["result"]["structuredContent"]
        assert auto_roi_data["source"] == "opencv_seam_analysis"
        assert len(auto_roi_data["rois"]) >= 3

        update_roi_call = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 13,
                "method": "tools/call",
                "params": {
                    "name": "update_elevator_rois_and_config",
                    "arguments": {
                        "elevator_id": elev.id,
                        "name": "对齐测试梯-精调",
                        "building": "C栋",
                        "door_block_time": 55,
                        "suspect_threshold": 75,
                        "rois": [
                            {"type": "door", "name": "精调门缝", "x": 280, "y": 60, "width": 80, "height": 360, "frame_width": 640, "frame_height": 480},
                            {"type": "detection", "name": "精调梯厢", "x": 80, "y": 40, "width": 480, "height": 400, "frame_width": 640, "frame_height": 480},
                        ],
                    },
                },
            },
        )
        assert update_roi_call.status_code == 200
        upd_data = update_roi_call.json()["result"]["structuredContent"]
        assert upd_data["ok"] is True
        assert upd_data["roi_count"] == 2
        assert upd_data["door_block_time"] == 55

        # list_elevators & get_elevator_detail must now expose ROIs and config thresholds
        list_data = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "list_elevators", "arguments": {"project": "C栋"}}},
        ).json()["result"]["structuredContent"]
        assert list_data["elevators"][0]["roi_count"] == 2
        assert list_data["elevators"][0]["config"]["door_block_time"] == 55

        detail_data = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 15, "method": "tools/call", "params": {"name": "get_elevator_detail", "arguments": {"elevator_id": elev.id}}},
        ).json()["result"]["structuredContent"]
        assert len(detail_data["rois"]) == 2
        assert detail_data["config"]["suspect_threshold"] == 75

        # draw_current_rois=True renders overlay image cleanly
        overlay_snap = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 16,
                "method": "tools/call",
                "params": {"name": "get_elevator_snapshot", "arguments": {"elevator_id": elev.id, "draw_current_rois": True}},
            },
        ).json()["result"]
        assert overlay_snap["structuredContent"]["draw_current_rois"] is True
        assert len([c for c in overlay_snap["content"] if c.get("type") == "image"]) == 1

        # confirm_door_baseline & update_system_settings succeed
        baseline_res = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 17, "method": "tools/call", "params": {"name": "confirm_door_baseline", "arguments": {"elevator_id": elev.id, "note": "MCP核验通过"}}},
        )
        assert baseline_res.json()["result"]["structuredContent"]["ok"] is True
        saved_cal = elevator_service.get_elevator(elev.id).last_calibration
        assert saved_cal.door_baseline_status == "verified"
        assert saved_cal.door_baseline_required is False
        assert saved_cal.door_baseline_note == "MCP核验通过"

        settings_res = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={
                "jsonrpc": "2.0",
                "id": 18,
                "method": "tools/call",
                "params": {"name": "update_system_settings", "arguments": {"alarm_cooldown": 95, "evidence_retention_days": 45}},
            },
        )
        settings_data = settings_res.json()["result"]["structuredContent"]
        assert settings_data["ok"] is True
        assert {"alarm_cooldown", "evidence_retention_days"} <= set(settings_data["updated_fields"])
        assert system_config.alarm_cooldown == 95
        assert isolated_config_path.is_file()
        assert app.state.storage_maintenance_service.get_policy().evidence_retention_days == 45

        ops_mcp = client.post(
            "/api/mcp",
            headers=mcp_headers,
            json={"jsonrpc": "2.0", "id": 19, "method": "tools/call", "params": {"name": "get_storage_and_ops_status", "arguments": {}}},
        ).json()["result"]["structuredContent"]
        assert "storage" in ops_mcp and "license" in ops_mcp

        # 6. Verify Built-in AI Agent bidirectional parity (read-only + ops mutations + plan-mode guard)
        detail_agent = _execute_agent_tool(app, "get_elevator_detail", {"elevator_id": elev.id}, allow_mutations=False, llm_service=app.state.ai_llm_service)
        assert detail_agent["roi_count"] == 2
        alarms_agent = _execute_agent_tool(app, "list_alarms", {"elevator_id": elev.id}, allow_mutations=False, llm_service=app.state.ai_llm_service)
        assert alarms_agent["count"] == 1
        wo_agent = _execute_agent_tool(app, "list_work_orders", {"elevator_id": elev.id}, allow_mutations=False, llm_service=app.state.ai_llm_service)
        assert wo_agent["count"] == 1
        ops_agent = _execute_agent_tool(app, "get_storage_and_ops_status", {}, allow_mutations=False, llm_service=app.state.ai_llm_service)
        assert "storage" in ops_agent
        audit_agent = _execute_agent_tool(app, "list_audit_events", {"limit": 10}, allow_mutations=False, llm_service=app.state.ai_llm_service)
        assert "events" in audit_agent

        with pytest.raises(ValueError, match="write_tools_blocked_in_plan_mode"):
            _execute_agent_tool(app, "handle_alarm", {"alarm_id": alarm.id, "action": "resolve"}, allow_mutations=False, llm_service=app.state.ai_llm_service)
        with pytest.raises(ValueError, match="write_tools_blocked_in_plan_mode"):
            _execute_agent_tool(app, "add_work_order_note", {"work_order_id": wo.id, "note": "plan blocked"}, allow_mutations=False, llm_service=app.state.ai_llm_service)

        note_res = _execute_agent_tool(app, "add_work_order_note", {"work_order_id": wo.id, "note": "AI协同跟进", "operator_name": "AI助手"}, allow_mutations=True, llm_service=app.state.ai_llm_service)
        assert note_res["ok"] is True
        handle_res = _execute_agent_tool(app, "handle_alarm", {"alarm_id": alarm.id, "action": "resolve", "handler": "AI助手", "note": "已自动恢复"}, allow_mutations=True, llm_service=app.state.ai_llm_service)
        assert handle_res["ok"] is True
        assert alarm_service.get_alarm(alarm.id).status == AlarmStatus.RESOLVED
    finally:
        elevator_service._monitors.clear()
        elevator_service.shutdown()
        alarm_service.stop()
        app.state.runtime = prev_runtime
        bind_fallback_runtime(prev_fallback)
        config_api.CONFIG_PATH = prev_config_path
        config_api.set_auth_config(prev_fallback.system_config if prev_fallback else None)
        for key, value in prev_state.items():
            setattr(app.state, key, value)
