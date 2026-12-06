import time
import threading

import numpy as np

from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.models.elevator import Elevator
from backend.services.replay_evaluation_service import ReplayEvaluationService
from backend.services.validation_workbench_service import ValidationWorkbenchService


def test_feedback_quality_is_grouped_per_elevator(tmp_path):
    service = ValidationWorkbenchService(tmp_path)
    service.save_manifest("field-feedback", {
        "samples": [
            {"sample_id": "a", "elevator_id": "e-1", "alarm_type": "trap", "expected": True, "predicted": True, "review_status": "confirmed"},
            {"sample_id": "b", "elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True, "review_status": "excluded"},
            {"sample_id": "c", "elevator_id": "e-2", "alarm_type": "trap", "expected": False, "predicted": True, "review_status": "excluded"},
        ],
    })

    quality = service.get_elevator_feedback_quality("field-feedback", "e-1")

    assert quality["labelled_count"] == 2
    assert quality["false_positive_rate"] == 0.5
    assert quality["by_alarm_type"]["trap"]["true_alarms"] == 1


def test_replay_task_completes_without_media_and_never_auto_applies(tmp_path):
    service = ReplayEvaluationService(tmp_path / "data" / "validation")
    elevator = Elevator(id="e-1", name="E1")
    task = service.submit(
        elevator=elevator,
        manifest_name="field-feedback",
        samples=[
            {"elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True},
            {"elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True},
            {"elevator_id": "e-1", "alarm_type": "door_block", "expected": False, "predicted": True},
        ],
    )
    for _ in range(50):
        result = service.get(task["task_id"])
        if result["status"] in {"completed", "failed"}:
            break
        time.sleep(0.02)

    assert result["status"] == "completed"
    assert result["result"]["recommendation"]["auto_apply"] is False


def test_replay_submission_returns_while_worker_is_busy(monkeypatch, tmp_path):
    service = ReplayEvaluationService(tmp_path / "data" / "validation")
    started = threading.Event()
    release = threading.Event()

    def slow_media(_source):
        started.set()
        release.wait(timeout=2.0)
        return None

    monkeypatch.setattr(service, "_analyze_media", slow_media)
    started_at = time.monotonic()
    task = service.submit(
        elevator=Elevator(id="e-async", name="Async"),
        manifest_name="field-feedback",
        samples=[{"elevator_id": "e-async", "source": "event.mp4", "expected": True, "predicted": True}],
    )
    submit_elapsed = time.monotonic() - started_at

    assert submit_elapsed < 0.1
    assert started.wait(timeout=1.0)
    assert service.get(task["task_id"])["status"] in {"queued", "running"}
    release.set()


def test_live_monitor_frame_processing_does_not_wait_for_busy_replay(monkeypatch, tmp_path):
    service = ReplayEvaluationService(tmp_path / "data" / "validation")
    started = threading.Event()
    release = threading.Event()

    def slow_media(_source):
        started.set()
        release.wait(timeout=2.0)
        return None

    monkeypatch.setattr(service, "_analyze_media", slow_media)
    service.submit(
        elevator=Elevator(id="e-live", name="Live"),
        manifest_name="field-feedback",
        samples=[{"elevator_id": "e-live", "source": "event.mp4", "expected": True, "predicted": True}],
    )
    assert started.wait(timeout=1.0)

    monitor = ElevatorMonitor(ElevatorConfig())
    started_at = time.monotonic()
    monitor._process_frame(np.zeros((32, 32, 3), dtype=np.uint8))
    elapsed = time.monotonic() - started_at
    release.set()

    assert elapsed < 0.2
