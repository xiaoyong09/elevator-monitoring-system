from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.models.elevator import ElevatorCalibration, ElevatorConfig, ElevatorStateEnum, ROIPosition  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402


def make_temp_dir(prefix: str) -> Path:
    base_dir = Path(tempfile.gettempdir()) / "elevator-monitor-soak-runtime"
    base_dir.mkdir(parents=True, exist_ok=True)
    path = base_dir / f"{prefix}-{uuid.uuid4().hex[:8]}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def install_runtime(db_service, alarm_service, elevator_service, system_config):
    previous = {
        "db_service": main_module.db_service,
        "alarm_service": main_module.alarm_service,
        "voice_service": main_module.voice_service,
        "elevator_service": main_module.elevator_service,
        "system_config": main_module.system_config,
    }

    main_module.db_service = db_service
    main_module.alarm_service = alarm_service
    main_module.voice_service = None
    main_module.elevator_service = elevator_service
    main_module.system_config = system_config

    set_alarm_service(alarm_service)
    set_elevator_service(elevator_service)
    set_config(system_config)

    return previous


def restore_runtime(previous):
    main_module.db_service = previous["db_service"]
    main_module.alarm_service = previous["alarm_service"]
    main_module.voice_service = previous["voice_service"]
    main_module.elevator_service = previous["elevator_service"]
    main_module.system_config = previous["system_config"]

    set_alarm_service(previous["alarm_service"])
    set_elevator_service(previous["elevator_service"])
    set_config(previous["system_config"])


class FakeLiveMonitor:
    def __init__(self):
        self._frame_counter = 0
        self._started_at = time.time()
        self.config = type(
            "Config",
            (),
            {
                "suspect_threshold": 240,
                "tip_notification_time": 90,
                "door_block_time": 75,
                "door_stable_time": 4,
                "door_variance_threshold": 680.0,
                "flow_threshold": 0.42,
                "door_consecutive_frames": 6,
            },
        )()

    def is_running(self):
        return True

    def _now_iso(self) -> str:
        return datetime.now().isoformat()

    def get_diagnostics(self):
        self._frame_counter += 1
        age_seconds = max(0.0, time.time() - self._started_at)
        return {
            "latest_frame_available": True,
            "last_frame_at": self._now_iso(),
            "last_frame_age_seconds": 0.0,
            "last_error": None,
            "read_failures": 0,
            "fps": 12,
            "stream_state": "streaming",
            "first_frame_received": True,
            "reconnect_attempts": 0,
            "frozen_frame_suspected": False,
            "frame_repeat_count": 0,
            "frame_repeat_seconds": 0.0,
            "frame_signature_changed_at": self._now_iso(),
            "effective_online": True,
            "uptime_seconds": round(age_seconds, 2),
        }

    def get_latest_frame(self):
        frame = np.zeros((240, 320, 3), dtype=np.uint8)
        frame[:, :, 1] = 110
        frame[:, :, 2] = self._frame_counter % 255
        return frame

    def get_latest_stats(self):
        return {
            "state": {
                "fps": 12,
            },
            "door": {
                "is_open": False,
                "variance": 160 + (self._frame_counter % 20),
            },
            "motion": {
                "is_running": False,
                "flow_mag": 0.08,
            },
        }

    def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
        return [self.get_latest_frame() for _ in range(12)]

    def auto_calibrate(self, frames):
        self.config.door_variance_threshold = 760.0
        self.config.flow_threshold = 0.58
        return None


@dataclass
class SoakStep:
    cycle: int
    name: str
    status: str
    duration_ms: int
    detail: str


class DetailPageSoakRunner:
    def __init__(self, duration_seconds: int, interval_seconds: float, report_path: Path):
        self.duration_seconds = duration_seconds
        self.interval_seconds = interval_seconds
        self.report_path = report_path
        self.steps: list[SoakStep] = []
        self.temp_dir: Path | None = None
        self.client: TestClient | None = None
        self.previous_runtime = None
        self.elevator_service: ElevatorService | None = None
        self.elevator_id: str | None = None

    def add_step(self, cycle: int, name: str, status: str, started_at: float, detail: str):
        self.steps.append(
            SoakStep(
                cycle=cycle,
                name=name,
                status=status,
                duration_ms=int((time.time() - started_at) * 1000),
                detail=detail,
            )
        )

    def setup(self):
        self.temp_dir = make_temp_dir("detail-page-soak")
        db_path = self.temp_dir / "detail-page-soak.db"
        db_service = DatabaseService(str(db_path))
        alarm_service = AlarmService(db_service)
        elevator_service = ElevatorService(db_service, alarm_service)
        system_config = SystemConfig(
            db_path=str(db_path),
            enable_voice=True,
            enable_push=False,
            push_enabled=False,
            tts_enabled=True,
            auth_enabled=False,
            tts_engine="pyttsx3",
            voice_volume=0.8,
        )

        self.previous_runtime = install_runtime(
            db_service=db_service,
            alarm_service=alarm_service,
            elevator_service=elevator_service,
            system_config=system_config,
        )
        self.elevator_service = elevator_service
        self.client = TestClient(main_module.app)

        elevator = elevator_service.create_elevator(
            name=f"detail-soak-{uuid.uuid4().hex[:8]}",
            rtsp_url="rtsp://127.0.0.1:8554/detail-soak",
            location="Detail Soak Lobby",
            building="Soak Tower",
            floor="1F",
            camera_ip="127.0.0.1",
            camera_vendor="hikvision",
            camera_model="K32HV2-LT 4MM",
            has_audio=True,
        )
        elevator.rois = [
            ROIPosition(x=12, y=18, width=36, height=42, type="door", name="Door ROI"),
        ]
        elevator.last_calibration = ElevatorCalibration(
            mode="auto",
            completed_at=datetime.now(),
            sample_count=12,
            sample_target=30,
            duration_seconds=10.0,
            config=ElevatorConfig(
                suspect_threshold=240,
                tip_notification_time=90,
                door_block_time=75,
                door_stable_time=4,
                door_variance_threshold=760.0,
                flow_threshold=0.58,
                consecutive_frames=6,
            ),
            previous_config=ElevatorConfig(),
        )
        elevator.last_calibration.confirm_door_baseline(
            config=elevator.config,
            door_roi=elevator.get_roi("door"),
            note="Initial soak baseline confirmed",
        )
        elevator.update_state(ElevatorStateEnum.RUNNING)
        elevator_service.update_elevator(elevator)
        elevator_service._monitors[elevator.id] = FakeLiveMonitor()
        self.elevator_id = elevator.id

    def teardown(self):
        if self.client is not None:
            self.client.close()
        if self.previous_runtime is not None:
            restore_runtime(self.previous_runtime)
        if self.temp_dir is not None:
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    def expect(self, response, statuses: set[int], cycle: int, name: str, started_at: float):
        if response.status_code not in statuses:
            body = response.text[:300]
            self.add_step(cycle, name, "FAIL", started_at, f"status={response.status_code} body={body}")
            raise RuntimeError(f"{name} returned {response.status_code}: {body}")
        self.add_step(cycle, name, "PASS", started_at, f"status={response.status_code}")

    def run_cycle(self, cycle: int):
        assert self.client is not None
        assert self.elevator_id is not None

        started_at = time.time()
        response = self.client.get(f"/elevators/{self.elevator_id}")
        self.expect(response, {200}, cycle, "spa_detail_route", started_at)

        started_at = time.time()
        response = self.client.get(f"/elevators/{self.elevator_id}/config")
        self.expect(response, {200}, cycle, "spa_config_route", started_at)

        started_at = time.time()
        response = self.client.get(f"/api/elevators/{self.elevator_id}")
        self.expect(response, {200}, cycle, "detail_api", started_at)

        started_at = time.time()
        response = self.client.get(f"/api/elevators/{self.elevator_id}/diagnostics")
        self.expect(response, {200}, cycle, "diagnostics_api", started_at)

        started_at = time.time()
        response = self.client.get(f"/api/elevators/{self.elevator_id}/stats")
        self.expect(response, {200}, cycle, "stats_api", started_at)

        started_at = time.time()
        response = self.client.get(f"/api/elevators/{self.elevator_id}/snapshot")
        self.expect(response, {200}, cycle, "snapshot_api", started_at)

        if cycle % 3 == 0:
            started_at = time.time()
            response = self.client.get("/api/config/voice/preflight")
            self.expect(response, {200}, cycle, "voice_preflight_local", started_at)

            started_at = time.time()
            response = self.client.get("/api/config/voice/preflight", params={"elevator_id": self.elevator_id})
            self.expect(response, {200}, cycle, "voice_preflight_camera", started_at)

        if cycle % 6 == 0:
            started_at = time.time()
            response = self.client.put(
                f"/api/elevators/{self.elevator_id}",
                json={
                    "config": {
                        "suspect_threshold": 240,
                        "tip_notification_time": 90,
                        "door_block_time": 75,
                        "door_stable_time": 5,
                        "door_variance_threshold": 820.0,
                        "flow_threshold": 0.58,
                        "consecutive_frames": 6,
                    },
                    "rois": [
                        {
                            "x": 14,
                            "y": 18,
                            "width": 36,
                            "height": 42,
                            "type": "door",
                            "name": "Door ROI",
                        }
                    ],
                },
            )
            self.expect(response, {200}, cycle, "config_update_pending_baseline", started_at)

            started_at = time.time()
            response = self.client.post(
                f"/api/elevators/{self.elevator_id}/door-baseline/confirm",
                json={"note": f"Soak cycle {cycle} baseline verified"},
            )
            self.expect(response, {200}, cycle, "door_baseline_confirm", started_at)

    def run(self):
        self.setup()
        failures: list[str] = []
        started_at = time.time()
        deadline = started_at + self.duration_seconds
        cycle = 0

        try:
            while time.time() < deadline:
                cycle += 1
                try:
                    self.run_cycle(cycle)
                except Exception as exc:  # noqa: BLE001
                    failures.append(str(exc))
                    break

                remaining = deadline - time.time()
                if remaining > 0:
                    time.sleep(min(self.interval_seconds, remaining))
        finally:
            ended_at = time.time()
            self.report_path.parent.mkdir(parents=True, exist_ok=True)
            report = {
                "started_at": datetime.fromtimestamp(started_at).isoformat(),
                "ended_at": datetime.fromtimestamp(ended_at).isoformat(),
                "duration_seconds": round(ended_at - started_at, 2),
                "requested_duration_seconds": self.duration_seconds,
                "interval_seconds": self.interval_seconds,
                "cycles_completed": cycle,
                "result": "PASS" if not failures else "FAIL",
                "failures": failures,
                "steps": [asdict(step) for step in self.steps],
            }
            self.report_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.teardown()

        return 0 if not failures else 1


def build_parser():
    parser = argparse.ArgumentParser(
        description="Run a long-duration soak against detail-page routes and APIs in an isolated local app runtime.",
    )
    parser.add_argument("--duration-seconds", type=int, default=1800, help="how long to run the soak")
    parser.add_argument("--interval-seconds", type=float, default=5.0, help="delay between cycles")
    parser.add_argument(
        "--report-json",
        default="logs/detail-page-soak-report.json",
        help="where to write the soak report",
    )
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    report_path = Path(args.report_json)
    if not report_path.is_absolute():
        report_path = ROOT / report_path

    runner = DetailPageSoakRunner(
        duration_seconds=args.duration_seconds,
        interval_seconds=args.interval_seconds,
        report_path=report_path,
    )
    return runner.run()


if __name__ == "__main__":
    raise SystemExit(main())
