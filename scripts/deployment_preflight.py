#!/usr/bin/env python
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


REPO_ROOT = Path(__file__).resolve().parents[1]


class PreflightError(RuntimeError):
    pass


class DeploymentPreflightRunner:
    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.base_url = args.base_url.rstrip("/")
        self.timeout = args.timeout
        self.opener = build_opener(ProxyHandler({}))
        self.report = {
            "base_url": self.base_url,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "result": "UNKNOWN",
            "health": {},
            "readiness": {},
        }

    def request_json(self, path: str) -> tuple[int, dict]:
        url = f"{self.base_url}{path}"
        request = Request(url, method="GET")
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                return response.status, json.loads(response.read().decode("utf-8", errors="replace"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(body) if body else {}
            except json.JSONDecodeError:
                payload = {"detail": body}
            return exc.code, payload
        except URLError as exc:
            raise PreflightError(f"request to {url} failed: {exc}") from exc

    def has_blocking_readiness(self, readiness_payload: dict) -> bool:
        release_card = readiness_payload.get("release_blocker_card") or {}
        return (
            readiness_payload.get("overall_status") == "fail"
            or int(readiness_payload.get("blocking_count") or 0) > 0
            or release_card.get("status") == "blocked"
            or int(release_card.get("blocking_count") or 0) > 0
        )

    def run(self) -> int:
        health_status, health_payload = self.request_json("/health")
        if health_status != 200:
            raise PreflightError(f"health check failed with status {health_status}")
        self.report["health"] = health_payload

        readiness_status, readiness_payload = self.request_json("/api/system/deployment-readiness")
        if readiness_status != 200:
            raise PreflightError(f"deployment readiness failed with status {readiness_status}")
        self.report["readiness"] = readiness_payload

        if self.has_blocking_readiness(readiness_payload):
            self.report["result"] = "FAIL"
            return 1

        self.report["result"] = "WARN" if readiness_payload.get("overall_status") == "warn" else "PASS"
        return 0

    def print_summary(self):
        readiness = self.report.get("readiness", {})
        checks = readiness.get("checks", [])
        release_card = readiness.get("release_blocker_card") or {}
        release_items = release_card.get("items") or []

        print("")
        print("=== Deployment Preflight ===")
        print(f"Health: {self.report.get('health', {}).get('status', 'unknown')}")
        print(f"Result: {self.report.get('result', 'UNKNOWN')}")
        print(
            "Readiness: "
            f"{readiness.get('overall_status', 'unknown').upper()} "
            f"({int(readiness.get('blocking_count') or 0)} fail checks, "
            f"{int(readiness.get('warning_count') or 0)} warnings)"
        )
        if release_card:
            print(
                "Release blockers: "
                f"{int(release_card.get('blocking_count') or 0)} blocked item(s), "
                f"{int(release_card.get('issue_count') or 0)} category(ies)"
            )
            if release_card.get("summary"):
                print(f"  {release_card.get('summary')}")
            for item in release_items:
                print(f"  -> {item.get('label', item.get('key', 'unknown'))}: {int(item.get('count') or 0)}")
        print("")
        for item in checks:
            print(f"[{item.get('status', 'unknown').upper()}] {item.get('key', 'unknown')}: {item.get('summary', '')}")
            if item.get("status") in {"warn", "fail"}:
                for action in item.get("suggested_actions", [])[:3]:
                    print(f"  -> {action}")
        print("")
        print("Reminder: disable Windows sleep / auto screen-off before wallboard or live RTSP testing.")
        print("Reminder: settings-page voice tests only prove local PC speaker playback unless a vendor talkback adapter is delivered.")
        print("")
        if self.args.report_json:
            print(f"Report: {self.args.report_json}")

    def write_report(self):
        if not self.args.report_json:
            return

        report_path = Path(self.args.report_json)
        if not report_path.is_absolute():
            report_path = REPO_ROOT / report_path
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(self.report, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Non-destructive deployment preflight for elevator monitor field delivery.",
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="backend base url")
    parser.add_argument("--timeout", type=float, default=10.0, help="http request timeout in seconds")
    parser.add_argument(
        "--report-json",
        default="logs/deployment-preflight.json",
        help="path to save the deployment preflight report json",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    runner = DeploymentPreflightRunner(args)
    try:
        exit_code = runner.run()
    except Exception as exc:  # noqa: BLE001
        runner.report["result"] = "FAIL"
        runner.report["error"] = str(exc)
        exit_code = 1
    finally:
        runner.write_report()
        runner.print_summary()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
