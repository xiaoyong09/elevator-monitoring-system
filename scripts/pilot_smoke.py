#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


REPO_ROOT = Path(__file__).resolve().parents[1]


class SmokeError(RuntimeError):
    pass


class PilotSmokeRunner:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.base_url = args.base_url.rstrip("/")
        self.timeout = args.timeout
        self.opener = build_opener(ProxyHandler({}))
        self.report = {
            "base_url": self.base_url,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "steps": [],
        }
        self.elevator_id: str | None = None
        self.alarm_id: str | None = None

    def add_step(self, name: str, status: str, detail: str, payload: dict | list | None = None):
        step = {
            "name": name,
            "status": status,
            "detail": detail,
        }
        if payload is not None:
            step["payload"] = payload
        self.report["steps"].append(step)

    def request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, str, bytes]:
        url = f"{self.base_url}{path}"
        data = None
        headers = {}
        if self.args.operator_token:
            headers["X-Operator-Token"] = self.args.operator_token
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.status, response.headers.get("Content-Type", ""), response.read()
        except HTTPError as exc:
            return exc.code, exc.headers.get("Content-Type", ""), exc.read()
        except URLError as exc:
            raise SmokeError(f"request to {url} failed: {exc}") from exc

    def request_json(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict | list]:
        status, _, body = self.request(method, path, payload)
        text = body.decode("utf-8", errors="replace")
        try:
            return status, json.loads(text) if text else {}
        except json.JSONDecodeError as exc:
            raise SmokeError(f"non-json response from {path}: {text[:200]}") from exc

    def expect_status(self, actual: int, expected: int, name: str, detail: str):
        if actual != expected:
            raise SmokeError(f"{name} failed: expected {expected}, got {actual}. {detail}")

    def check_deployment_readiness(self) -> dict:
        status_code, payload = self.request_json("GET", "/api/system/deployment-readiness")
        self.expect_status(status_code, 200, "deployment_readiness", "deployment readiness endpoint unavailable")

        checks = payload.get("checks", []) if isinstance(payload, dict) else []
        blocking_summaries = [
            item.get("summary", "blocking deployment issue")
            for item in checks
            if item.get("status") == "fail"
        ]
        warning_summaries = [
            item.get("summary", "deployment warning")
            for item in checks
            if item.get("status") == "warn"
        ]

        if payload.get("overall_status") == "fail" or payload.get("blocking_count", 0):
            self.add_step(
                "deployment_readiness",
                "FAIL",
                "blocking deployment issues detected",
                payload,
            )
            raise SmokeError("; ".join(blocking_summaries) or "deployment readiness reported blocking items")

        if payload.get("overall_status") == "warn" or payload.get("warning_count", 0):
            self.add_step(
                "deployment_readiness",
                "WARN",
                "; ".join(warning_summaries) or "deployment readiness reported warnings",
                payload,
            )
            return payload

        self.add_step("deployment_readiness", "PASS", "deployment readiness check passed", payload)
        return payload

    def get_diagnostics(self) -> dict:
        if not self.elevator_id:
            return {}
        status_code, payload = self.request_json("GET", f"/api/elevators/{self.elevator_id}/diagnostics")
        if status_code == 200 and isinstance(payload, dict):
            return payload
        return {}

    def resolve_db_path(self) -> Path:
        if self.args.db_path:
            db_path = Path(self.args.db_path)
        else:
            config_path = REPO_ROOT / "config" / "system.json"
            if not config_path.exists():
                raise SmokeError(f"config file not found: {config_path}")
            config_data = json.loads(config_path.read_text(encoding="utf-8"))
            db_path = Path(config_data.get("db_path", "./data/elevator.db"))

        if not db_path.is_absolute():
            db_path = REPO_ROOT / db_path
        return db_path.resolve()

    def resolve_evidence_dir(self) -> Path | None:
        if not self.args.evidence_dir:
            return None

        evidence_dir = Path(self.args.evidence_dir)
        if not evidence_dir.is_absolute():
            evidence_dir = REPO_ROOT / evidence_dir
        evidence_dir.mkdir(parents=True, exist_ok=True)
        return evidence_dir

    def write_evidence_bytes(self, filename: str, content: bytes) -> str | None:
        evidence_dir = self.resolve_evidence_dir()
        if not evidence_dir:
            return None

        path = evidence_dir / filename
        path.write_bytes(content)
        return str(path)

    def write_evidence_json(self, filename: str, payload: dict | list) -> str | None:
        evidence_dir = self.resolve_evidence_dir()
        if not evidence_dir:
            return None

        path = evidence_dir / filename
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def wait_for_alarm(self, alarm_id: str, expected_status: str, seconds: float = 5.0) -> dict:
        deadline = time.time() + seconds
        while time.time() < deadline:
            status_code, payload = self.request_json("GET", f"/api/alarms/{alarm_id}")
            if status_code == 200 and payload.get("status") == expected_status:
                return payload
            time.sleep(0.5)
        raise SmokeError(f"alarm {alarm_id} did not reach status {expected_status} in time")

    def wait_for_snapshot(self, seconds: float) -> None:
        deadline = time.time() + seconds
        last_failure = None
        while time.time() < deadline:
            status_code, content_type, body = self.request("GET", f"/api/elevators/{self.elevator_id}/snapshot")
            if status_code == 200 and content_type.startswith("image/") and body:
                self.add_step("snapshot", "PASS", "snapshot endpoint returned an image")
                return
            if content_type.startswith("application/json") and body:
                try:
                    last_failure = json.loads(body.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    last_failure = None
            time.sleep(1.0)
        if last_failure:
            raise SmokeError(f"snapshot endpoint did not return an image before timeout: {last_failure}")
        raise SmokeError("snapshot endpoint did not return an image before timeout")

    def fetch_snapshot_bytes(self) -> tuple[int, str, bytes]:
        return self.request("GET", f"/api/elevators/{self.elevator_id}/snapshot")

    def export_diagnostics_evidence(self, name: str) -> dict:
        diagnostics = self.get_diagnostics()
        saved_path = self.write_evidence_json(f"{name}.diagnostics.json", diagnostics) if diagnostics else None
        self.add_step(
            name,
            "PASS" if diagnostics else "INFO",
            "diagnostics exported" if diagnostics else "diagnostics unavailable",
            {"saved_path": saved_path, "diagnostics": diagnostics},
        )
        return diagnostics

    def save_snapshot_evidence(self, name: str) -> None:
        status_code, content_type, body = self.fetch_snapshot_bytes()
        if status_code != 200 or not content_type.startswith("image/") or not body:
            raise SmokeError(f"{name} failed: snapshot endpoint did not return an image")

        saved_path = self.write_evidence_bytes(f"{name}.jpg", body)
        self.add_step(name, "PASS", "snapshot saved", {"saved_path": saved_path})

    def inject_synthetic_alarm(self) -> str:
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))

        from backend.models.alarm import create_trap_alarm
        from backend.services.database import DatabaseService

        db_service = DatabaseService(str(self.resolve_db_path()))
        elevator = db_service.get_elevator(self.elevator_id)
        if not elevator:
            raise SmokeError(f"elevator not found in db for synthetic alarm: {self.elevator_id}")

        alarm = create_trap_alarm(elevator)
        alarm.description = f"Synthetic pilot smoke alarm for {elevator.name}"
        db_service.save_alarm(alarm)
        return alarm.id

    def run(self) -> int:
        unique_suffix = uuid.uuid4().hex[:8]
        elevator_name = f"{self.args.name_prefix}-{unique_suffix}"

        try:
            status_code, payload = self.request_json("GET", "/health")
            self.expect_status(status_code, 200, "health_check", "health endpoint unavailable")
            self.add_step("health_check", "PASS", "backend health endpoint reachable", payload)

            status_code, payload = self.request_json("GET", "/api/config")
            self.expect_status(status_code, 200, "config_read", "config endpoint unavailable")
            self.add_step("config_read", "PASS", "config endpoint reachable", payload)

            self.check_deployment_readiness()

            create_payload = {
                "name": elevator_name,
                "rtsp_url": self.args.rtsp_url,
                "location": self.args.location,
                "building": self.args.building,
                "floor": self.args.floor,
                "camera_ip": self.args.camera_ip,
                "camera_port": self.args.camera_port,
                "has_audio": self.args.has_audio,
                "config": {
                    "suspect_threshold": 240,
                    "tip_notification_time": 90,
                    "door_block_time": 75,
                    "door_stable_time": 4,
                    "door_variance_threshold": 650,
                    "flow_threshold": 0.5,
                    "consecutive_frames": 6,
                },
            }
            status_code, payload = self.request_json("POST", "/api/elevators", create_payload)
            self.expect_status(status_code, 200, "create_elevator", "create elevator request failed")
            self.elevator_id = payload["id"]
            self.add_step("create_elevator", "PASS", "test elevator created", payload)

            status_code, payload = self.request_json("GET", "/api/elevators")
            self.expect_status(status_code, 200, "list_elevators", "list request failed")
            if not any(item["id"] == self.elevator_id for item in payload):
                raise SmokeError("created elevator not found in list response")
            self.add_step("list_elevators", "PASS", "created elevator found in list")

            update_payload = {
                "location": f"{self.args.location} Updated",
                "config": {
                    "suspect_threshold": 300,
                    "tip_notification_time": 120,
                    "door_block_time": 80,
                    "door_stable_time": 5,
                    "door_variance_threshold": 700,
                    "flow_threshold": 0.6,
                    "consecutive_frames": 7,
                },
                "rois": [
                    {
                        "x": 10,
                        "y": 20,
                        "width": 30,
                        "height": 40,
                        "type": "door",
                        "name": "Pilot Door ROI",
                    }
                ],
            }
            status_code, payload = self.request_json("PUT", f"/api/elevators/{self.elevator_id}", update_payload)
            self.expect_status(status_code, 200, "update_elevator", "update request failed")
            self.add_step("update_elevator", "PASS", "elevator config updated", payload)

            status_code, payload = self.request_json("GET", f"/api/elevators/{self.elevator_id}")
            self.expect_status(status_code, 200, "get_elevator", "detail request failed")
            if payload.get("rois", [{}])[0].get("name") != "Pilot Door ROI":
                raise SmokeError("updated ROI was not returned by detail endpoint")
            self.add_step("get_elevator", "PASS", "elevator detail returned updated payload", payload)

            if self.args.start_monitor:
                status_code, payload = self.request_json("POST", f"/api/elevators/{self.elevator_id}/start")
                if status_code != 200:
                    diagnostics = payload.get("detail", {}).get("diagnostics", {}) if isinstance(payload, dict) else {}
                    raise SmokeError(
                        f"start_monitor failed with status {status_code}: "
                        f"{payload}. diagnostics={diagnostics}"
                    )
                self.add_step("start_monitor", "PASS", "monitor start endpoint succeeded", payload)
            else:
                self.add_step("start_monitor", "SKIP", "live monitor step skipped; pass --start-monitor to enable")

            if self.args.require_snapshot:
                if not self.args.start_monitor:
                    raise SmokeError("--require-snapshot requires --start-monitor")
                self.wait_for_snapshot(self.args.snapshot_timeout)
                if self.args.evidence_dir:
                    self.save_snapshot_evidence("snapshot-before-calibration")
                    self.export_diagnostics_evidence("diagnostics-before-calibration")
            else:
                self.add_step("snapshot", "SKIP", "snapshot step skipped; pass --require-snapshot to enable")

            if self.args.run_calibrate:
                if not self.args.start_monitor:
                    raise SmokeError("--run-calibrate requires --start-monitor")
                status_code, payload = self.request_json("POST", f"/api/elevators/{self.elevator_id}/calibrate")
                self.expect_status(status_code, 200, "calibrate", "calibrate request failed")
                self.add_step("calibrate", "PASS", "calibration endpoint succeeded", payload)
                if self.args.evidence_dir:
                    self.export_diagnostics_evidence("diagnostics-after-calibration")
            else:
                self.add_step("calibrate", "SKIP", "calibration step skipped; pass --run-calibrate to enable")

            if self.args.restart_monitor:
                if not self.args.start_monitor:
                    raise SmokeError("--restart-monitor requires --start-monitor")
                status_code, payload = self.request_json("POST", f"/api/elevators/{self.elevator_id}/restart")
                self.expect_status(status_code, 200, "restart_monitor", "restart request failed")
                self.add_step("restart_monitor", "PASS", "monitor restart endpoint succeeded", payload)

                if self.args.require_snapshot:
                    self.wait_for_snapshot(self.args.snapshot_timeout)
                    if self.args.evidence_dir:
                        self.save_snapshot_evidence("snapshot-after-restart")
                        self.export_diagnostics_evidence("diagnostics-after-restart")
            else:
                self.add_step("restart_monitor", "SKIP", "restart step skipped; pass --restart-monitor to enable")

            if self.args.synthetic_alarm:
                self.alarm_id = self.inject_synthetic_alarm()
                self.add_step("inject_alarm", "PASS", "synthetic alarm inserted into sqlite", {"alarm_id": self.alarm_id})

                alarm_payload = self.wait_for_alarm(self.alarm_id, "pending")
                self.add_step("alarm_visible", "PASS", "synthetic alarm visible through api", alarm_payload)

                status_code, payload = self.request_json(
                    "POST",
                    f"/api/alarms/{self.alarm_id}/start-handle",
                    {"handler": "pilot-smoke", "note": "synthetic smoke acceptance"},
                )
                self.expect_status(status_code, 200, "alarm_start_handle", "could not mark alarm handling")
                self.add_step("alarm_start_handle", "PASS", "alarm moved to handling", payload)

                handled_payload = self.wait_for_alarm(self.alarm_id, "handling")
                self.add_step("alarm_handling_visible", "PASS", "handling status persisted", handled_payload)

                status_code, payload = self.request_json(
                    "POST",
                    f"/api/alarms/{self.alarm_id}/resolve",
                    {"handler": "pilot-smoke", "note": "synthetic smoke resolved"},
                )
                self.expect_status(status_code, 200, "alarm_resolve", "could not resolve alarm")
                self.add_step("alarm_resolve", "PASS", "alarm resolve endpoint succeeded", payload)

                resolved_payload = self.wait_for_alarm(self.alarm_id, "resolved")
                self.add_step("alarm_resolved_visible", "PASS", "resolved status persisted", resolved_payload)
            else:
                self.add_step("inject_alarm", "SKIP", "synthetic alarm step skipped")

            if self.args.cleanup:
                status_code, payload = self.request_json("DELETE", f"/api/elevators/{self.elevator_id}")
                self.expect_status(status_code, 200, "cleanup_elevator", "failed to delete smoke elevator")
                self.add_step("cleanup_elevator", "PASS", "smoke elevator deleted", payload)
            else:
                self.add_step("cleanup_elevator", "SKIP", "cleanup skipped; pass --cleanup to delete the test elevator")

            self.report["result"] = "PASS"
            return 0
        except Exception as exc:  # noqa: BLE001
            diagnostics = self.get_diagnostics()
            if diagnostics:
                self.add_step("diagnostics", "INFO", "latest monitor diagnostics", diagnostics)
            self.add_step("runner_error", "FAIL", str(exc))
            self.report["result"] = "FAIL"
            return 1
        finally:
            if self.args.report_json:
                report_path = Path(self.args.report_json)
                if not report_path.is_absolute():
                    report_path = REPO_ROOT / report_path
                report_path.parent.mkdir(parents=True, exist_ok=True)
                report_path.write_text(
                    json.dumps(self.report, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

    def print_summary(self):
        print("")
        print("=== Pilot Smoke Report ===")
        for step in self.report["steps"]:
            print(f"[{step['status']}] {step['name']}: {step['detail']}")
        print("")
        print(f"Result: {self.report.get('result', 'UNKNOWN')}")
        if self.args.report_json:
            print(f"Report: {self.args.report_json}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Semi-automated pilot smoke runner for elevator monitoring delivery checks.",
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="backend base url")
    parser.add_argument("--rtsp-url", default="rtsp://127.0.0.1:8554/pilot-smoke", help="rtsp url for the smoke elevator")
    parser.add_argument("--name-prefix", default="pilot-smoke", help="prefix for the generated elevator name")
    parser.add_argument("--location", default="Pilot Lobby", help="location label for the smoke elevator")
    parser.add_argument("--building", default="Pilot Tower", help="building label for the smoke elevator")
    parser.add_argument("--floor", default="1F", help="floor label for the smoke elevator")
    parser.add_argument("--camera-ip", default="127.0.0.1", help="camera ip for the smoke elevator")
    parser.add_argument("--camera-port", type=int, default=554, help="camera port for the smoke elevator")
    parser.add_argument("--timeout", type=float, default=10.0, help="http request timeout in seconds")
    parser.add_argument("--snapshot-timeout", type=float, default=15.0, help="seconds to wait for snapshot image")
    parser.add_argument("--db-path", default="", help="optional sqlite db path used for synthetic alarm injection")
    parser.add_argument("--report-json", default="logs/pilot-smoke-report.json", help="path to save the smoke report json")
    parser.add_argument("--evidence-dir", default="", help="optional directory to store diagnostics json and snapshot evidence")
    parser.add_argument("--operator-token", default="", help="optional shared operator token for protected write endpoints")
    parser.add_argument("--start-monitor", action="store_true", help="attempt live monitor start")
    parser.add_argument("--require-snapshot", action="store_true", help="require snapshot success after monitor start")
    parser.add_argument("--run-calibrate", action="store_true", help="run calibration after snapshot succeeds")
    parser.add_argument("--restart-monitor", action="store_true", help="restart monitor after calibration and re-check snapshot")
    parser.add_argument(
        "--synthetic-alarm",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="insert a synthetic alarm into sqlite and verify handle/resolve flow",
    )
    parser.add_argument("--cleanup", action="store_true", help="delete the smoke elevator when finished")
    parser.add_argument("--has-audio", action=argparse.BooleanOptionalAction, default=True, help="set has_audio on the smoke elevator")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    runner = PilotSmokeRunner(args)
    exit_code = runner.run()
    runner.print_summary()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
