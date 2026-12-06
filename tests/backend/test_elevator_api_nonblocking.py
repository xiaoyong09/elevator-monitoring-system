import asyncio
import threading
import time
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from backend.api import elevators as elevators_api
from backend.api.elevators import set_elevator_service
from backend.models.elevator import Elevator
from backend.runtime_context import bind_fallback_runtime, get_fallback_runtime


class FakeElevator:
    id = "elevator-slow-start"


class FakeElevatorService:
    def __init__(self):
        self.start_thread_id = None

    def get_elevator(self, elevator_id):
        return FakeElevator()

    def start_monitor(self, elevator_id):
        self.start_thread_id = threading.get_ident()
        return True


def test_start_monitor_offloads_blocking_lifecycle_work_from_request_thread():
    previous_runtime = get_fallback_runtime()
    service = FakeElevatorService()
    set_elevator_service(service)
    request_thread_id = threading.get_ident()

    try:
        response = asyncio.run(elevators_api.start_monitor("elevator-slow-start", None, None))
    finally:
        bind_fallback_runtime(previous_runtime)

    assert response["elevator_id"] == "elevator-slow-start"
    assert response["message"]
    assert service.start_thread_id is not None
    assert service.start_thread_id != request_thread_id


class FakeCalibrationMonitor:
    def __init__(self):
        self.collect_thread_id = None
        self.calibrate_thread_id = None
        self.config = SimpleNamespace(
            suspect_threshold=90,
            tip_notification_time=20,
            door_block_time=60,
            door_stable_time=3,
            door_variance_threshold=500.0,
            flow_threshold=0.5,
            door_consecutive_frames=5,
            door_cycle_window_seconds=120,
            door_cycle_count_threshold=3,
            door_cycle_cooldown=120,
        )

    def get_latest_frame(self):
        return object()

    def collect_calibration_frames(self, duration_seconds=10.0, sample_count=30):
        self.collect_thread_id = threading.get_ident()
        time.sleep(0.2)
        return [object()] * 10

    def auto_calibrate(self, frames):
        self.calibrate_thread_id = threading.get_ident()
        time.sleep(0.05)


class FakeCalibrationService:
    def __init__(self):
        self.elevator = Elevator(id="elevator-calibration", name="Calibration Elevator")
        self.monitor = FakeCalibrationMonitor()
        self.updated = False

    def get_elevator(self, elevator_id):
        return self.elevator

    def get_monitor(self, elevator_id):
        return self.monitor

    def get_monitor_diagnostics(self, elevator_id):
        return {"elevator_id": elevator_id, "summary": "ok"}

    def update_elevator(self, elevator):
        self.updated = True
        self.elevator = elevator
        return True


def test_calibration_offloads_sampling_from_event_loop():
    previous_runtime = get_fallback_runtime()
    service = FakeCalibrationService()
    set_elevator_service(service)
    request_thread_id = threading.get_ident()

    async def run_with_probe():
        calibration_task = asyncio.create_task(
            elevators_api.calibrate_elevator("elevator-calibration", None, None)
        )
        started_at = time.perf_counter()
        await asyncio.sleep(0.02)
        probe_elapsed = time.perf_counter() - started_at
        response = await calibration_task
        return probe_elapsed, response

    try:
        probe_elapsed, response = asyncio.run(run_with_probe())
    finally:
        bind_fallback_runtime(previous_runtime)

    assert probe_elapsed < 0.1
    assert response["message"] == "校准完成"
    assert service.updated is True
    assert service.monitor.collect_thread_id is not None
    assert service.monitor.collect_thread_id != request_thread_id
    assert service.monitor.calibrate_thread_id is not None
    assert service.monitor.calibrate_thread_id != request_thread_id


class FailingCalibrationPersistenceService(FakeCalibrationService):
    def update_elevator(self, elevator):
        raise RuntimeError("database write failed")


def test_calibration_persistence_failure_returns_structured_monitor_error():
    previous_runtime = get_fallback_runtime()
    service = FailingCalibrationPersistenceService()
    set_elevator_service(service)

    try:
        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(elevators_api.calibrate_elevator("elevator-calibration", None, None))
    finally:
        bind_fallback_runtime(previous_runtime)

    error = exc_info.value
    assert error.status_code == 500
    assert error.detail["code"] == "calibration_persist_failed"
    assert error.detail["diagnostics"]["last_error"] == "calibration_persist_failed"
    assert error.detail["diagnostics"]["persist_error"] == "database write failed"


class FakeBlockingUpdateService:
    def __init__(self):
        self.elevator = Elevator(id="elevator-roi-save", name="ROI Save Elevator")
        self.update_thread_id = None

    def get_elevator(self, elevator_id):
        return self.elevator

    def update_door_baseline_tracking(self, elevator, *, baseline_config=None, baseline_door_roi=None):
        return None

    def update_elevator(self, elevator):
        self.update_thread_id = threading.get_ident()
        time.sleep(0.2)
        self.elevator = elevator
        return True

    def is_monitor_running(self, elevator_id):
        return False


def test_update_elevator_offloads_runtime_save_from_event_loop():
    previous_runtime = get_fallback_runtime()
    service = FakeBlockingUpdateService()
    set_elevator_service(service)
    request_thread_id = threading.get_ident()
    request = elevators_api.UpdateElevatorRequest(
        rois=[
            elevators_api.ROIPositionRequest(
                type="door",
                name="Door ROI",
                x=1,
                y=2,
                width=30,
                height=40,
            ),
            elevators_api.ROIPositionRequest(
                type="detection",
                name="Detection ROI",
                x=50,
                y=60,
                width=70,
                height=80,
            ),
        ]
    )

    async def run_with_probe():
        update_task = asyncio.create_task(
            elevators_api.update_elevator("elevator-roi-save", request, None, None)
        )
        started_at = time.perf_counter()
        await asyncio.sleep(0.02)
        probe_elapsed = time.perf_counter() - started_at
        response = await update_task
        return probe_elapsed, response

    try:
        probe_elapsed, response = asyncio.run(run_with_probe())
    finally:
        bind_fallback_runtime(previous_runtime)

    assert probe_elapsed < 0.1
    assert response["id"] == "elevator-roi-save"
    assert [roi["type"] for roi in response["rois"]] == ["door", "detection"]
    assert service.update_thread_id is not None
    assert service.update_thread_id != request_thread_id
