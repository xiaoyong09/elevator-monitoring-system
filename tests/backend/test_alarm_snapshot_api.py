import shutil
import sys
import time
import queue
import uuid
from io import BytesIO
import json
from pathlib import Path
import zipfile

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.api.alarms import set_alarm_service  # noqa: E402
from backend.api.config import set_config  # noqa: E402
from backend.api.elevators import set_elevator_service  # noqa: E402
from backend.models.alarm import Alarm, AlarmType  # noqa: E402
from backend.models.config import SystemConfig  # noqa: E402
from backend.models.elevator import RecognitionProfile  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def drain_alarm_jobs(elevator_service: ElevatorService):
    elevator_service.process_pending_alarm_jobs()


@pytest.fixture
def alarm_snapshot_client():
    temp_dir = make_test_dir("alarm-snapshot")
    db_path = temp_dir / "alarm-snapshot.db"
    runtime_root = temp_dir / "runtime"
    runtime_root.mkdir(parents=True, exist_ok=True)

    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    alarm_service.start()
    elevator_service = ElevatorService(db_service, alarm_service)
    system_config = SystemConfig(
        db_path=str(db_path),
        enable_voice=False,
        enable_push=False,
        push_enabled=False,
        tts_enabled=False,
    )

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

    client = TestClient(main_module.app)

    try:
        yield client, elevator_service, temp_dir
    finally:
        alarm_service.stop()
        main_module.db_service = previous["db_service"]
        main_module.alarm_service = previous["alarm_service"]
        main_module.voice_service = previous["voice_service"]
        main_module.elevator_service = previous["elevator_service"]
        main_module.system_config = previous["system_config"]
        set_alarm_service(previous["alarm_service"])
        set_elevator_service(previous["elevator_service"])
        set_config(previous["system_config"])
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_trap_alarm_persists_snapshot_path_when_frame_exists(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Snapshot Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-snapshot",
        location="Alarm Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarms = client.get("/api/alarms").json()
    assert len(alarms) == 1
    assert alarms[0]["images"]


def test_trap_alarm_does_not_duplicate_existing_pending_alarm(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Duplicate Trap Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/duplicate-trap",
        location="Alarm Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    create_calls = []
    original_create_trap_alarm = elevator_service.alarm_service.create_trap_alarm

    def spy_create_trap_alarm(elevator_record):
        create_calls.append(elevator_record.id)
        return original_create_trap_alarm(elevator_record)

    elevator_service.alarm_service.create_trap_alarm = spy_create_trap_alarm

    context = type("Context", (), {"elevator_id": elevator.id})()
    elevator_service._handle_alarm(context)
    elevator_service._handle_alarm(context)
    drain_alarm_jobs(elevator_service)

    alarms = client.get("/api/alarms").json()
    assert create_calls == [elevator.id]
    assert len(alarms) == 1
    assert alarms[0]["alarm_type"] == "trap"


def test_cabin_object_event_is_ignored_after_object_recognition_removal(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Object Cleanup Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/object-cleanup",
        location="Object Lobby",
    )

    class FakeMonitor:
        def get_latest_stats(self):
            return {
                "occupancy": {
                    "state": "object",
                    "confidence": 0.74,
                    "reason": "static_object",
                }
            }

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=160, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    assert not hasattr(elevator_service, "_handle_cabin_object")
    drain_alarm_jobs(elevator_service)

    alarms = client.get("/api/alarms").json()
    work_orders = client.get("/api/work-orders").json()

    assert alarms == []
    assert work_orders == []


def test_door_cycle_event_creates_alarm_work_order_with_snapshot(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Door Cycle Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/door-cycle",
        location="Door Lobby",
    )

    class FakeMonitor:
        def get_latest_stats(self):
            return {
                "door": {
                    "is_open": True,
                    "cycle_count": 3,
                }
            }

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=120, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    context = type("Context", (), {"elevator_id": elevator.id})()

    elevator_service._handle_door_cycle(
        context,
        cycle_count=3,
        window_seconds=120,
        threshold=3,
    )
    elevator_service._handle_door_cycle(
        context,
        cycle_count=4,
        window_seconds=120,
        threshold=3,
    )
    drain_alarm_jobs(elevator_service)

    alarms = client.get("/api/alarms").json()
    work_orders = client.get("/api/work-orders").json()

    assert len(alarms) == 1
    assert alarms[0]["alarm_type"] == "door_cycle"
    assert alarms[0]["images"]
    assert alarms[0]["extra_data"]["door_cycle"]["cycle_count"] == 3
    assert len(work_orders) == 1
    assert work_orders[0]["work_order_type"] == "door_cycle"
    assert work_orders[0]["snapshot_path"] == alarms[0]["images"][0]


def test_alarm_creation_survives_snapshot_failure_and_records_reason(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Snapshot Elevator 2",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-snapshot-2",
        location="Alarm Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return None

    elevator_service._monitors[elevator.id] = FakeMonitor()

    elevator_service._handle_door_block(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarms = client.get("/api/alarms").json()
    assert len(alarms) == 1
    assert alarms[0]["images"] == []
    assert alarms[0]["extra_data"]["snapshot_capture"]["success"] is False


def test_alarm_snapshot_prefers_trigger_buffered_frame_when_available(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Trigger Buffer Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-trigger-buffer",
        location="Alarm Lobby",
    )

    class FakeMonitor:
        def get_frame_near(self, occurred_at):
            self.requested_at = occurred_at
            return np.full((24, 24, 3), fill_value=30, dtype=np.uint8)

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=220, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()

    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    assert alarm["extra_data"]["snapshot_capture"]["success"] is True
    assert alarm["extra_data"]["snapshot_capture"]["source"] == "trigger_buffer"

    image_response = client.get(f"/api/alarms/{alarm['id']}/images/0")
    assert image_response.status_code == 200
    decoded = cv2.imdecode(np.frombuffer(image_response.content, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert decoded is not None
    assert float(decoded.mean()) < 120.0


def test_alarm_image_endpoint_serves_saved_snapshot(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Snapshot Elevator 3",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-snapshot-3",
        location="Alarm Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=120, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    image_response = client.get(f"/api/alarms/{alarm['id']}/images/0")

    assert image_response.status_code == 200
    assert image_response.headers["content-type"].startswith("image/")


def test_alarm_image_endpoint_rejects_path_traversal_reference(alarm_snapshot_client):
    client, elevator_service, temp_dir = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Path Traversal Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/path-traversal",
        location="Alarm Lobby",
    )
    runtime_root = Path(elevator_service.db.db_path).resolve().parent.parent
    malicious_reference = Path(
        "..",
        "outside-secret.jpg",
    ).as_posix()
    outside_file = (runtime_root / malicious_reference).resolve(strict=False)
    outside_file.write_bytes(b"outside-secret")

    alarm = Alarm(
        id="alarm-path-traversal",
        elevator_id=elevator.id,
        elevator_name=elevator.name,
        alarm_type=AlarmType.TRAP,
        location="Alarm Lobby",
        images=[malicious_reference],
    )
    elevator_service.alarm_service.alarm_repository.save(alarm)

    assert (runtime_root / malicious_reference).resolve(strict=False) == outside_file.resolve(strict=False)

    image_response = client.get(f"/api/alarms/{alarm.id}/images/0")

    assert image_response.status_code == 404
    assert image_response.content != outside_file.read_bytes()


def test_elevator_snapshot_endpoint_returns_structured_error_when_frame_read_fails(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Broken Snapshot Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/broken-snapshot",
        location="Broken Snapshot Lobby",
    )

    class BrokenMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            return {
                "is_running": True,
                "latest_frame_available": False,
            }

        def get_latest_frame(self, include_stale=False):
            raise RuntimeError("camera busy")

    elevator_service._monitors[elevator.id] = BrokenMonitor()

    response = client.get(f"/api/elevators/{elevator.id}/snapshot?include_stale=true")

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == "snapshot_read_failed"
    assert detail["diagnostics"]["snapshot_error"] == "camera busy"


def test_alarm_records_detection_snapshot_when_monitor_stats_exist(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Evidence Stats Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-evidence-stats",
        location="Alarm Lobby",
    )
    latest_stats = {
        "door": {"is_open": False, "variance": 120.0},
        "people": {"detected": True, "confidence": 0.87},
        "motion": {"is_running": False, "flow_mag": 0.02},
    }

    class FakeMonitor:
        def get_latest_stats(self):
            return latest_stats

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=120, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    latest_stats["people"]["confidence"] = 0.01

    alarm = client.get("/api/alarms").json()[0]

    evidence = alarm["extra_data"]["detection_snapshot"]
    assert evidence["stats"]["people"]["confidence"] == 0.87
    assert evidence["captured_at"]


def test_alarm_freezes_trigger_context_with_tracks_door_and_parameter_version(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Trigger Context Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-trigger-context",
        location="Alarm Lobby",
    )
    elevator.recognition_profile = RecognitionProfile(version=7, status="applied")
    latest_stats = {
        "door": {"state": "closed", "is_open": False},
        "evidence_consensus": {"state": "confirmed", "confirmed": True},
        "occupancy": {
            "state": "person",
            "ai": {
                "active_track_ids": [42],
                "detections": [{"track_id": 42, "track_hits": 3, "dwell_seconds": 1.5}],
            },
        },
    }

    class FakeMonitor:
        def get_latest_stats(self):
            return latest_stats

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=120, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    trigger = alarm["extra_data"]["trigger_evidence"]
    parameters = alarm["extra_data"]["parameter_snapshot"]

    assert trigger["door"]["state"] == "closed"
    assert trigger["trajectory"]["active_track_ids"] == [42]
    assert trigger["trajectory"]["detections"][0]["track_id"] == 42
    assert trigger["parameter_version"] == 7
    assert parameters["recognition_profile_version"] == 7
    assert parameters["config"] == elevator.config.to_dict()


def test_alarm_event_video_uses_frozen_trigger_spool_when_ring_buffer_changes(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Frozen Video Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-frozen-video",
        location="Alarm Lobby",
    )
    frames = [
        {"frame": np.full((24, 24, 3), fill_value=50, dtype=np.uint8)},
        {"frame": np.full((24, 24, 3), fill_value=150, dtype=np.uint8)},
    ]

    class FakeMonitor:
        config = type("Config", (), {"event_recording_fps": 4.0})()

        def __init__(self):
            self.calls = 0

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

        def get_event_recording_frames(self, _occurred_at):
            self.calls += 1
            return frames if self.calls == 1 else []

    monitor = FakeMonitor()
    elevator_service._monitors[elevator.id] = monitor
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    video = alarm["extra_data"]["event_video"]
    assert monitor.calls == 1
    assert video["success"] is True
    assert video["source"] == "trigger_frame_spool"


def test_event_video_lookup_failure_is_retried(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Retry Video Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-retry-video",
        location="Alarm Lobby",
    )
    frames = [
        {"frame": np.full((24, 24, 3), fill_value=50, dtype=np.uint8)},
        {"frame": np.full((24, 24, 3), fill_value=150, dtype=np.uint8)},
    ]

    class FakeMonitor:
        config = type("Config", (), {"event_recording_fps": 4.0})()

        def __init__(self):
            self.calls = 0

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

        def get_event_recording_frames(self, _occurred_at):
            self.calls += 1
            if self.calls <= 2:
                raise RuntimeError("decoder busy")
            return frames

    monitor = FakeMonitor()
    elevator_service._monitors[elevator.id] = monitor
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)
    time.sleep(1.1)
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    video = alarm["extra_data"]["event_video"]
    assert monitor.calls >= 3
    assert video["success"] is True
    assert video["status"] == "ready"


def test_persisted_event_spool_is_recovered_after_service_restart(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Restart Video Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-restart-video",
        location="Alarm Lobby",
    )
    frames = [
        {"frame": np.full((24, 24, 3), fill_value=50, dtype=np.uint8)},
        {"frame": np.full((24, 24, 3), fill_value=150, dtype=np.uint8)},
    ]

    class FakeMonitor:
        config = type("Config", (), {"event_recording_fps": 4.0})()

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

        def get_event_recording_frames(self, _occurred_at):
            return frames

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())

    restarted = ElevatorService(elevator_service.db, elevator_service.alarm_service)
    assert restarted.resume_pending_alarm_media() == 1
    assert restarted.process_pending_alarm_jobs() == 1

    alarm = client.get("/api/alarms").json()[0]
    video = alarm["extra_data"]["event_video"]
    assert video["success"] is True
    assert video["source"] == "trigger_frame_spool"


def test_full_post_queue_retries_persisted_video_when_capacity_returns(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Queue Recovery Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-queue-recovery",
        location="Alarm Lobby",
    )
    frames = [
        {"frame": np.full((24, 24, 3), fill_value=50, dtype=np.uint8)},
        {"frame": np.full((24, 24, 3), fill_value=150, dtype=np.uint8)},
    ]

    class FakeMonitor:
        config = type("Config", (), {"event_recording_fps": 4.0})()

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

        def get_event_recording_frames(self, _occurred_at):
            return frames

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._alarm_post_queue = queue.Queue(maxsize=1)
    elevator_service._alarm_post_queue.put_nowait({"blocked": True})
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())

    pending_alarm = client.get("/api/alarms").json()[0]
    assert pending_alarm["extra_data"]["event_video"]["status"] == "retry_scheduled"
    assert pending_alarm["extra_data"]["event_video"]["spool_path"].endswith(".npz")

    elevator_service._alarm_post_queue.get_nowait()
    elevator_service._alarm_post_queue.task_done()
    time.sleep(1.1)
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    assert alarm["extra_data"]["event_video"]["success"] is True


def test_alarm_snapshot_does_not_overlay_detections_without_matching_source_frame(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm AI Overlay Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-ai-overlay",
        location="Alarm Lobby",
    )
    latest_stats = {
        "occupancy": {
            "state": "person",
            "ai": {
                "status": "inferred",
                "roi": {"x": 4, "y": 4, "width": 30, "height": 30},
                "detections": [
                    {
                        "label": "person",
                        "confidence": 0.91,
                        "box": {"x": 4, "y": 5, "width": 10, "height": 16},
                    }
                ],
            },
        }
    }

    class FakeMonitor:
        def get_latest_stats(self):
            return latest_stats

        def get_latest_frame(self):
            return np.zeros((48, 48, 3), dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    image_response = client.get(f"/api/alarms/{alarm['id']}/images/0")
    decoded = cv2.imdecode(np.frombuffer(image_response.content, dtype=np.uint8), cv2.IMREAD_COLOR)

    assert decoded is not None
    assert int(decoded.max()) == 0
    assert alarm["extra_data"]["snapshot_capture"]["annotated"] is False
    assert alarm['extra_data']['snapshot_capture']['annotation_alignment'] == 'unverified_raw_image_only'


def test_alarm_persists_nearby_evidence_frames(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Evidence Frames Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-evidence-frames",
        location="Alarm Lobby",
    )
    frames = [
        {"captured_at": "2026-05-01T10:00:00", "frame": np.full((24, 24, 3), fill_value=40, dtype=np.uint8)},
        {"captured_at": "2026-05-01T10:00:01", "frame": np.full((24, 24, 3), fill_value=120, dtype=np.uint8)},
    ]

    class FakeMonitor:
        def get_latest_stats(self):
            return {"door": {"is_open": False}}

        def get_frame_near(self, _occurred_at):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=220, dtype=np.uint8)

        def get_evidence_frames_near(self, occurred_at, max_age_seconds=5.0, limit=5):
            self.requested_at = occurred_at
            self.requested_limit = limit
            return frames

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]

    assert alarm["extra_data"]["evidence_capture"]["success"] is True
    assert alarm["extra_data"]["evidence_capture"]["frame_count"] == 2
    evidence_frames = alarm["extra_data"]["evidence_frames"]
    assert len(evidence_frames) == 2
    assert all(item["path"].endswith(".jpg") for item in evidence_frames)

    image_response = client.get(f"/api/alarms/{alarm['id']}/images/1")
    assert image_response.status_code == 200


def test_alarm_evidence_package_exports_summary_related_work_order_and_files(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Package Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-package",
        location="Alarm Package Lobby",
    )

    evidence_frames = [
        {"captured_at": "2026-05-01T10:00:00", "frame": np.full((24, 24, 3), fill_value=40, dtype=np.uint8)},
        {"captured_at": "2026-05-01T10:00:01", "frame": np.full((24, 24, 3), fill_value=120, dtype=np.uint8)},
    ]

    class FakeMonitor:
        def get_latest_stats(self):
            return {
                "door": {"is_open": False, "variance": 120.0},
                "people": {"detected": True, "confidence": 0.92},
            }

        def get_frame_near(self, _occurred_at):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=220, dtype=np.uint8)

        def get_evidence_frames_near(self, occurred_at, max_age_seconds=5.0, limit=5):
            self.requested_at = occurred_at
            self.requested_limit = limit
            return evidence_frames

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    handle_response = client.post(
        f"/api/alarms/{alarm['id']}/start-handle",
        json={"handler": "operator-a", "note": "investigating"},
    )
    assert handle_response.status_code == 200

    response = client.get(f"/api/alarms/{alarm['id']}/evidence-package.zip")

    assert response.status_code == 200
    assert "application/zip" in response.headers["content-type"]
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        assert "alarm-summary.json" in names
        assert "alarm-summary.md" in names
        assert "audit-events.json" in names
        assert "work-order.json" in names
        assert any(name.startswith("evidence/") and name.endswith(".jpg") for name in names)

        summary = json.loads(archive.read("alarm-summary.json").decode("utf-8"))
        assert summary["alarm"]["id"] == alarm["id"]
        assert summary["work_order"]["alarm_id"] == alarm["id"]
        assert summary["audit_events"][0]["action"] == "alarm.start_handle"
        assert any(item["status"] == "packaged" for item in summary["evidence_files"])

        work_order = json.loads(archive.read("work-order.json").decode("utf-8"))
        assert work_order["alarm_id"] == alarm["id"]


def test_alarm_evidence_package_still_exports_when_evidence_file_is_missing(alarm_snapshot_client):
    client, elevator_service, temp_dir = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Package Missing Evidence Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-package-missing",
        location="Alarm Package Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm_record = elevator_service.alarm_service.get_alarms(limit=1)[0]
    missing_reference = "logs/alarms/2026-05-01/elevator-missing/missing.jpg"
    alarm_record.images.append(missing_reference)
    elevator_service.alarm_service.alarm_repository.save(alarm_record)

    response = client.get(f"/api/alarms/{alarm_record.id}/evidence-package.zip")

    assert response.status_code == 200
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        summary = json.loads(archive.read("alarm-summary.json").decode("utf-8"))
        assert any(item["source_path"] == missing_reference and item["status"] == "missing" for item in summary["evidence_files"])


def test_alarm_evidence_package_still_exports_when_evidence_file_write_fails(alarm_snapshot_client, monkeypatch):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Package Failed Evidence Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-package-failed",
        location="Alarm Package Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm = client.get("/api/alarms").json()[0]
    original_write = zipfile.ZipFile.write

    def failing_evidence_write(self, filename, arcname=None, *args, **kwargs):
        if str(arcname or "").startswith("evidence/"):
            raise OSError("disk busy")
        return original_write(self, filename, arcname=arcname, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "write", failing_evidence_write)

    response = client.get(f"/api/alarms/{alarm['id']}/evidence-package.zip")

    assert response.status_code == 200
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        summary = json.loads(archive.read("alarm-summary.json").decode("utf-8"))
        assert any(
            item["status"] == "failed" and item.get("error") == "disk busy"
            for item in summary["evidence_files"]
        )


def test_alarm_evidence_package_marks_external_evidence_references(alarm_snapshot_client):
    client, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Alarm Package External Evidence Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/alarm-package-external",
        location="Alarm Package Lobby",
    )

    class FakeMonitor:
        def get_latest_frame(self):
            return np.full((24, 24, 3), fill_value=80, dtype=np.uint8)

    elevator_service._monitors[elevator.id] = FakeMonitor()
    elevator_service._handle_alarm(type("Context", (), {"elevator_id": elevator.id})())
    drain_alarm_jobs(elevator_service)

    alarm_record = elevator_service.alarm_service.get_alarms(limit=1)[0]
    external_reference = "https://example.com/evidence.jpg"
    alarm_record.images.append(external_reference)
    elevator_service.alarm_service.alarm_repository.save(alarm_record)

    response = client.get(f"/api/alarms/{alarm_record.id}/evidence-package.zip")

    assert response.status_code == 200
    with zipfile.ZipFile(BytesIO(response.content)) as archive:
        summary = json.loads(archive.read("alarm-summary.json").decode("utf-8"))
        assert any(
            item["source_path"] == external_reference and item["status"] == "external"
            for item in summary["evidence_files"]
        )


def test_alarm_evidence_package_returns_404_when_alarm_is_missing(alarm_snapshot_client):
    client, _, _ = alarm_snapshot_client

    response = client.get("/api/alarms/missing-alarm/evidence-package.zip")

    assert response.status_code == 404


def test_manual_event_video_retry_requeues_failed_media_without_changing_alarm_status(alarm_snapshot_client, monkeypatch):
    _, elevator_service, _ = alarm_snapshot_client
    elevator = elevator_service.create_elevator(
        name="Manual Video Retry Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/manual-video-retry",
        location="Alarm Package Lobby",
    )
    alarm = Alarm(
        id="manual-video-retry",
        elevator_id=elevator.id,
        elevator_name=elevator.name,
        alarm_type=AlarmType.TRAP,
        extra_data={"event_video": {"status": "failed", "reason": "event_recording_frames_insufficient"}},
    )
    monkeypatch.setattr(elevator_service.alarm_service, "get_alarm", lambda _alarm_id: alarm)

    retried = elevator_service.retry_alarm_media(alarm.id)

    assert retried is alarm
    assert alarm.status.value == "pending"
    assert alarm.extra_data["event_video"]["retryable"] is True
    assert alarm.extra_data["event_video"]["status"] == "retry_queued"
    assert alarm.extra_data["event_video"]["manual_retry_at"]
