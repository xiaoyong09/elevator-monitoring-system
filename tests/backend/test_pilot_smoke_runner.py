import json
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.deployment_preflight import DeploymentPreflightRunner
from scripts.pilot_smoke import PilotSmokeRunner, SmokeError


def test_pilot_smoke_runner_help():
    result = subprocess.run(
        [sys.executable, "scripts/pilot_smoke.py", "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "--base-url" in result.stdout
    assert "--synthetic-alarm" in result.stdout
    assert "--start-monitor" in result.stdout
    assert "--run-calibrate" in result.stdout
    assert "--restart-monitor" in result.stdout
    assert "--evidence-dir" in result.stdout
    assert "--operator-token" in result.stdout


def make_args():
    return Namespace(
        base_url="http://127.0.0.1:8000",
        rtsp_url="rtsp://127.0.0.1:8554/pilot-smoke",
        name_prefix="pilot-smoke",
        location="Pilot Lobby",
        building="Pilot Tower",
        floor="1F",
        camera_ip="127.0.0.1",
        camera_port=554,
        timeout=10.0,
        snapshot_timeout=15.0,
        db_path="",
        report_json="",
        evidence_dir="",
        operator_token="",
        start_monitor=False,
        require_snapshot=False,
        run_calibrate=False,
        restart_monitor=False,
        synthetic_alarm=True,
        cleanup=False,
        has_audio=True,
    )


def test_pilot_smoke_runner_raises_on_blocking_readiness(monkeypatch):
    runner = PilotSmokeRunner(make_args())

    def fake_request_json(method, path, payload=None):
        assert method == "GET"
        assert path == "/api/system/deployment-readiness"
        return 200, {
            "overall_status": "fail",
            "blocking_count": 1,
            "checks": [
                {
                    "key": "frontend_build",
                    "status": "fail",
                    "summary": "frontend dist index.html is missing",
                }
            ],
        }

    monkeypatch.setattr(runner, "request_json", fake_request_json)

    with pytest.raises(SmokeError, match="frontend dist index.html is missing"):
        runner.check_deployment_readiness()


def test_pilot_smoke_runner_records_warning_readiness(monkeypatch):
    runner = PilotSmokeRunner(make_args())

    def fake_request_json(method, path, payload=None):
        assert method == "GET"
        assert path == "/api/system/deployment-readiness"
        return 200, {
            "overall_status": "warn",
            "blocking_count": 0,
            "warning_count": 1,
            "checks": [
                {
                    "key": "voice_runtime",
                    "status": "warn",
                    "summary": "voice runtime is unavailable on this machine",
                }
            ],
        }

    monkeypatch.setattr(runner, "request_json", fake_request_json)

    payload = runner.check_deployment_readiness()

    assert payload["overall_status"] == "warn"
    assert runner.report["steps"][-1]["name"] == "deployment_readiness"
    assert runner.report["steps"][-1]["status"] == "WARN"


def test_deployment_preflight_help():
    result = subprocess.run(
        [sys.executable, "scripts/deployment_preflight.py", "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "--base-url" in result.stdout
    assert "--report-json" in result.stdout


def test_deployment_preflight_report_is_ascii_safe_for_windows_json_tools(tmp_path):
    report_path = tmp_path / "deployment-preflight.json"
    runner = DeploymentPreflightRunner(
        Namespace(
            base_url="http://127.0.0.1:8000",
            timeout=10.0,
            report_json=str(report_path),
        )
    )
    runner.report["result"] = "WARN"
    runner.report["readiness"] = {
        "checks": [
            {
                "key": "voice_delivery",
                "status": "warn",
                "details": {"vendor_label": "未识别", "name": "一栋1单元"},
            }
        ]
    }

    runner.write_report()

    raw = report_path.read_bytes()
    assert raw.isascii()
    assert json.loads(raw.decode("ascii"))["readiness"]["checks"][0]["details"]["vendor_label"] == "未识别"


def test_deployment_preflight_exports_release_blocker_card_as_fail(monkeypatch, tmp_path, capsys):
    report_path = tmp_path / "deployment-preflight.json"
    runner = DeploymentPreflightRunner(
        Namespace(
            base_url="http://127.0.0.1:8000",
            timeout=10.0,
            report_json=str(report_path),
        )
    )

    def fake_request_json(path):
        if path == "/health":
            return 200, {"status": "healthy"}
        assert path == "/api/system/deployment-readiness"
        return 200, {
            "overall_status": "warn",
            "blocking_count": 0,
            "warning_count": 1,
            "checks": [
                {"key": "write_access", "status": "fail", "summary": "write protection is disabled"},
                {"key": "elevator_inventory", "status": "fail", "summary": "field release is blocked"},
            ],
            "release_blocker_card": {
                "status": "blocked",
                "blocking_count": 9,
                "issue_count": 3,
                "summary": "缺失责任人 3 台、缺失自动校准 3 台、厂商未识别 3 台",
                "items": [
                    {"key": "missing_assignee", "label": "缺失责任人", "count": 3},
                    {"key": "missing_calibration", "label": "缺失自动校准", "count": 3},
                    {"key": "vendor_unknown", "label": "厂商未识别", "count": 3},
                ],
            },
        }

    monkeypatch.setattr(runner, "request_json", fake_request_json)

    assert runner.run() == 1
    assert runner.report["result"] == "FAIL"

    runner.write_report()
    runner.print_summary()

    exported = json.loads(report_path.read_text(encoding="utf-8"))
    release_card = exported["readiness"]["release_blocker_card"]
    assert release_card["status"] == "blocked"
    assert release_card["blocking_count"] == 9
    assert {item["key"] for item in release_card["items"]} == {
        "missing_assignee",
        "missing_calibration",
        "vendor_unknown",
    }

    output = capsys.readouterr().out
    assert "Result: FAIL" in output
    assert "Release blockers: 9 blocked item(s), 3 category(ies)" in output
