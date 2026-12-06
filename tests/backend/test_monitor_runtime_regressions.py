from pathlib import Path
import queue
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from datetime import datetime as real_datetime, timedelta

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.core.door_detector import AdaptiveDoorDetector, DoorROI  # noqa: E402
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor  # noqa: E402
from backend.core.motion_detector import MotionDetector  # noqa: E402
from backend.core.state_machine import ElevatorState, StateConfig, StateMachine  # noqa: E402
from backend.models.alarm import Alarm, AlarmType  # noqa: E402
from backend.models.elevator import ElevatorConfig as ElevatorModelConfig, ROIPosition  # noqa: E402
from backend.services.alarm_service import AlarmService  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402
from backend.services.elevator_service import ElevatorService  # noqa: E402


def test_alarm_from_dict_maps_removed_cabin_object_type_to_other():
    alarm = Alarm.from_dict(
        {
            "id": "legacy-cabin-object",
            "elevator_id": "elevator-1",
            "elevator_name": "Legacy Elevator",
            "alarm_type": "cabin_object",
        }
    )

    assert alarm.alarm_type == AlarmType.OTHER
    assert alarm.to_dict()["alarm_type"] == "other"


class FakeOpenedCapture:
    def __init__(self, width=1280, height=720):
        self.width = width
        self.height = height
        self.released = False

    def isOpened(self):
        return not self.released

    def set(self, *_args, **_kwargs):
        return True

    def get(self, prop):
        if prop == 3:
            return self.width
        if prop == 4:
            return self.height
        return 0

    def release(self):
        self.released = True


class FakeWarmupCapture(FakeOpenedCapture):
    def __init__(self, read_results, width=1280, height=720):
        super().__init__(width=width, height=height)
        self._read_results = list(read_results)
        self.read_count = 0

    def read(self):
        self.read_count += 1
        if self._read_results:
            return self._read_results.pop(0)
        return False, None


def make_test_dir(prefix: str) -> Path:
    root = Path.cwd() / "build" / "pytest-temp"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{prefix}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_elevator_monitor_initializes_frame_skip_from_config():
    monitor = ElevatorMonitor(ElevatorConfig(frame_skip=3))

    assert monitor._frame_skip == 3


def test_elevator_monitor_forwards_state_change_context_to_callbacks(capsys):
    monitor = ElevatorMonitor(ElevatorConfig(elevator_id="field-elevator"))
    observed = []

    def on_state_change(context, **kwargs):
        observed.append(
            {
                "elevator_id": context.elevator_id,
                "new_state": kwargs.get("new_state"),
                "reason": kwargs.get("reason"),
            }
        )

    monitor.register_callback("on_state_change", on_state_change)

    monitor._handle_state_change(
        monitor.state_machine.context,
        new_state="SUSPECT",
        reason="people_detected",
    )

    assert observed == [
        {
            "elevator_id": "field-elevator",
            "new_state": "SUSPECT",
            "reason": "people_detected",
        }
    ]
    assert "Callback error" not in capsys.readouterr().out


def test_elevator_monitor_no_longer_exposes_cabin_object_callbacks(capsys):
    monitor = ElevatorMonitor(ElevatorConfig(elevator_id="field-elevator"))

    monitor.register_callback("on_cabin_object", lambda **_kwargs: None)

    assert "on_cabin_object" not in monitor._callbacks
    assert not hasattr(monitor, "_maybe_emit_cabin_object")
    assert "Callback error" not in capsys.readouterr().out


def test_database_service_applies_wal_busy_timeout_and_foreign_keys():
    temp_dir = make_test_dir("runtime-db-pragmas")
    db_path = temp_dir / "runtime-db-pragmas.db"
    db_service = DatabaseService(str(db_path))

    try:
        with db_service._get_connection() as conn:
            journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]

        assert str(journal_mode).lower() == "wal"
        assert busy_timeout >= 15000
        assert foreign_keys == 1
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_database_service_does_not_reapply_wal_on_read_connections():
    db_service = object.__new__(DatabaseService)
    db_service._busy_timeout_ms = 15000

    class FakeCursor:
        def __init__(self):
            self.statements = []

        def execute(self, sql):
            self.statements.append(str(sql))

    class FakeConnection:
        def __init__(self):
            self.cursor_instance = FakeCursor()

        def cursor(self):
            return self.cursor_instance

    read_conn = FakeConnection()
    db_service._apply_connection_pragmas(read_conn, write=False)
    read_statements = [statement.replace(" ", "").upper() for statement in read_conn.cursor_instance.statements]

    assert "PRAGMAJOURNAL_MODE=WAL" not in read_statements
    assert "PRAGMABUSY_TIMEOUT=15000" in read_statements
    assert "PRAGMAFOREIGN_KEYS=ON" in read_statements

    write_conn = FakeConnection()
    db_service._apply_connection_pragmas(write_conn, write=True)
    write_statements = [statement.replace(" ", "").upper() for statement in write_conn.cursor_instance.statements]

    assert "PRAGMAJOURNAL_MODE=WAL" not in write_statements
    assert "PRAGMABUSY_TIMEOUT=15000" in write_statements
    assert "PRAGMAFOREIGN_KEYS=ON" in write_statements


def test_database_service_serializes_overlapping_writes(monkeypatch):
    temp_dir = make_test_dir("runtime-db-write-lock")
    db_path = temp_dir / "runtime-db-write-lock.db"
    db_service = DatabaseService(str(db_path))
    # This fake measures the database write lock only; project ownership and
    # notification transactions are covered using real SQLite in access tests.
    monkeypatch.setattr(db_service.project_access, 'register_alarm', lambda _conn, _alarm: None)

    active = {"count": 0, "max": 0}
    active_lock = threading.Lock()
    first_writer_entered = threading.Event()
    release_first_writer = threading.Event()

    class FakeCursor:
        rowcount = 1

        def execute(self, sql, _params=()):
            normalized = str(sql).strip().upper()
            if normalized.startswith("INSERT") or normalized.startswith("UPDATE"):
                with active_lock:
                    active["count"] += 1
                    active["max"] = max(active["max"], active["count"])
                    current_active = active["count"]
                if current_active == 1:
                    first_writer_entered.set()
                    release_first_writer.wait(timeout=1)
                time.sleep(0.03)
                with active_lock:
                    active["count"] -= 1
            return self

    class FakeConnection:
        def __init__(self):
            self.row_factory = None

        def cursor(self):
            return FakeCursor()

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr("backend.services.database.sqlite3.connect", lambda *_args, **_kwargs: FakeConnection())

    alarms = [
        Alarm(
            id=f"alarm-{index}",
            elevator_id="elevator-1",
            elevator_name="Runtime Elevator",
            alarm_type=AlarmType.TRAP,
        )
        for index in range(2)
    ]
    errors = []

    def write_alarm(alarm):
        try:
            db_service.save_alarm(alarm)
        except Exception as exc:  # pragma: no cover - test should stay green once fixed
            errors.append(exc)

    threads = [threading.Thread(target=write_alarm, args=(alarm,)) for alarm in alarms]

    try:
        threads[0].start()
        assert first_writer_entered.wait(timeout=1), "first writer never entered execute()"
        threads[1].start()
        time.sleep(0.05)
        release_first_writer.set()

        for thread in threads:
            thread.join(timeout=1)

        assert errors == []
        assert active["max"] == 1
    finally:
        release_first_writer.set()
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_monitor_reports_waiting_for_frame_before_first_frame(monkeypatch):
    fake_capture = FakeOpenedCapture()
    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", lambda _url: fake_capture)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/demo"))

    assert monitor.connect() is True

    diagnostics = monitor.get_diagnostics()

    assert diagnostics["stream_state"] == "waiting_for_frame"
    assert diagnostics["first_frame_received"] is False
    assert diagnostics["last_frame_age_seconds"] is None
    assert diagnostics["reconnect_attempts"] == 0


def test_monitor_returns_frame_nearest_requested_timestamp(monkeypatch):
    class FakeDateTime:
        current = real_datetime(2026, 4, 22, 11, 0, 0)

        @classmethod
        def now(cls):
            return cls.current

    monkeypatch.setattr("backend.core.elevator_monitor.datetime", FakeDateTime)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/frame-buffer"))
    frame_a = np.full((12, 12, 3), fill_value=10, dtype=np.uint8)
    frame_b = np.full((12, 12, 3), fill_value=90, dtype=np.uint8)
    frame_c = np.full((12, 12, 3), fill_value=180, dtype=np.uint8)

    monitor._handle_frame_success(frame_a)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(frame_b)
    requested_at = FakeDateTime.current + timedelta(milliseconds=150)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(frame_c)

    nearest = monitor.get_frame_near(requested_at)

    assert np.array_equal(nearest, frame_b)


def test_monitor_connect_primes_initial_frame_during_startup_warmup(monkeypatch):
    frame = np.full((24, 32, 3), 127, dtype=np.uint8)
    fake_capture = FakeWarmupCapture(
        read_results=[
            (False, None),
            (False, None),
            (True, frame),
        ]
    )
    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", lambda _url: fake_capture)
    monkeypatch.setattr("backend.core.elevator_monitor.time.sleep", lambda _seconds: None)

    monitor = ElevatorMonitor(
        ElevatorConfig(
            rtsp_url="rtsp://127.0.0.1:8554/demo",
            camera_vendor="hikvision",
        )
    )

    assert monitor.connect() is True

    diagnostics = monitor.get_diagnostics()

    assert fake_capture.read_count >= 3
    assert diagnostics["stream_state"] == "streaming"
    assert diagnostics["first_frame_received"] is True
    assert diagnostics["latest_frame_available"] is True
    assert monitor.get_latest_frame() is not None


def test_monitor_connect_resets_elapsed_state_timer(monkeypatch):
    fake_capture = FakeOpenedCapture()
    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", lambda _url: fake_capture)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/demo"))
    monitor._last_state_tick_at = 123.4

    assert monitor.connect() is True
    assert monitor._last_state_tick_at is None


def test_monitor_enters_reconnecting_state_after_threshold_failures(monkeypatch):
    fake_capture = FakeOpenedCapture()
    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", lambda _url: fake_capture)

    monitor = ElevatorMonitor(
        ElevatorConfig(
            rtsp_url="rtsp://127.0.0.1:8554/demo",
            max_read_failures=2,
        )
    )

    assert monitor.connect() is True

    monitor._is_running = True
    monitor._stream_state = "streaming"
    monitor._is_connected = True

    monitor._handle_read_failure()
    monitor._handle_read_failure()

    diagnostics = monitor.get_diagnostics()

    assert diagnostics["stream_state"] == "reconnecting"
    assert diagnostics["reconnect_attempts"] == 1
    assert diagnostics["is_connected"] is False
    assert fake_capture.released is True


def test_reconnect_attempt_counter_is_not_double_counted_within_one_recovery_cycle(monkeypatch):
    fake_capture = FakeOpenedCapture()
    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", lambda _url: fake_capture)

    monitor = ElevatorMonitor(
        ElevatorConfig(
            rtsp_url="rtsp://127.0.0.1:8554/demo",
            max_read_failures=2,
        )
    )

    assert monitor.connect() is True

    monitor._is_running = True
    monitor._stream_state = "streaming"
    monitor._is_connected = True

    monitor._handle_read_failure()
    monitor._handle_read_failure()

    reconnect_urls = []
    monkeypatch.setattr(monitor, "_open_capture", lambda url: reconnect_urls.append(url) or True)

    monitor._attempt_reconnect()

    diagnostics = monitor.get_diagnostics()

    assert diagnostics["reconnect_attempts"] == 1
    assert reconnect_urls == ["rtsp://127.0.0.1:8554/demo"]


def test_start_monitor_uses_runtime_config_without_keyword_errors(monkeypatch):
    temp_dir = make_test_dir("runtime-monitor")
    db_path = temp_dir / "runtime.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Runtime Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime",
        location="Runtime Lobby",
    )

    captured = {}

    class FakeMonitor:
        def __init__(self, config):
            captured["config"] = config

        def set_door_roi(self, *args, **kwargs):
            return None

        def add_mask_roi(self, *args, **kwargs):
            return None

        def set_detection_roi(self, *args, **kwargs):
            return None

        def register_callback(self, *args, **kwargs):
            return None

        def connect(self):
            return True

        def start(self):
            return None

        def is_running(self):
            return True

    monkeypatch.setattr("backend.services.elevator_service.ElevatorMonitor", FakeMonitor)

    try:
        assert elevator_service.start_monitor(elevator.id) is True
        assert captured["config"].door_consecutive_frames == elevator.config.consecutive_frames
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_service_delegates_monitor_start_to_lifecycle_service():
    temp_dir = make_test_dir("monitor-lifecycle-delegation")
    db_path = temp_dir / "monitor.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)

    calls = []

    class LifecycleStub:
        def start_monitor(self, elevator_id):
            calls.append(elevator_id)
            return True

    elevator_service.monitor_lifecycle = LifecycleStub()

    try:
        assert elevator_service.start_monitor("elevator-1") is True
        assert calls == ["elevator-1"]
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_update_elevator_hot_applies_roi_and_config_to_running_monitor():
    temp_dir = make_test_dir("runtime-monitor-hot-roi")
    db_path = temp_dir / "runtime-monitor-hot-roi.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Runtime Hot ROI Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-hot-roi",
        location="Runtime Lobby",
    )

    class FakeMonitor:
        def __init__(self):
            self.applied = []

        def apply_elevator_settings(self, elevator_record):
            self.applied.append(
                {
                    "suspect_threshold": elevator_record.config.suspect_threshold,
                    "rois": [(roi.type, roi.x, roi.y, roi.width, roi.height) for roi in elevator_record.rois],
                }
            )

    fake_monitor = FakeMonitor()
    elevator_service._monitors[elevator.id] = fake_monitor
    elevator.config = ElevatorModelConfig(
        suspect_threshold=240,
        tip_notification_time=60,
        door_block_time=60,
        door_stable_time=3,
        door_variance_threshold=500.0,
        flow_threshold=0.3,
        consecutive_frames=5,
    )
    elevator.rois = [
        ROIPosition(x=11, y=12, width=30, height=40, type="door", name="Door ROI"),
        ROIPosition(x=50, y=60, width=90, height=120, type="detection", name="Detection ROI"),
    ]

    try:
        assert elevator_service.update_elevator(elevator) is True

        assert fake_monitor.applied == [
            {
                "suspect_threshold": 240,
                "rois": [
                    ("door", 11, 12, 30, 40),
                    ("detection", 50, 60, 90, 120),
                ],
            }
        ]
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_start_monitor_registers_on_stats_callback_and_emits_service_event(monkeypatch):
    temp_dir = make_test_dir("runtime-monitor-stats-callback")
    db_path = temp_dir / "runtime-monitor-stats-callback.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Runtime Stats Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-stats",
        location="Runtime Lobby",
    )

    captured = {"callbacks": {}}
    observed = []
    elevator_service.register_callback(
        "on_stats",
        lambda elevator_id, stats: observed.append({"elevator_id": elevator_id, "stats": stats}),
    )

    class FakeMonitor:
        def __init__(self, _config):
            return None

        def set_door_roi(self, *args, **kwargs):
            return None

        def add_mask_roi(self, *args, **kwargs):
            return None

        def set_detection_roi(self, *args, **kwargs):
            return None

        def set_floor_display_roi(self, *args, **kwargs):
            return None

        def register_callback(self, event, callback):
            captured["callbacks"][event] = callback

        def connect(self):
            return True

        def start(self):
            return None

        def is_running(self):
            return True

    monkeypatch.setattr("backend.services.elevator_service.ElevatorMonitor", FakeMonitor)

    try:
        assert elevator_service.start_monitor(elevator.id) is True
        assert "on_stats" in captured["callbacks"]

        sample_stats = {
            "door": {"is_open": False, "variance": 120.0},
            "motion": {"is_running": True, "flow_mag": 0.42},
            "state": {"fps": 5},
        }
        captured["callbacks"]["on_stats"](stats=sample_stats)

        assert observed == [{"elevator_id": elevator.id, "stats": sample_stats}]
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_start_monitor_applies_floor_display_roi(monkeypatch):
    temp_dir = make_test_dir("runtime-floor-display")
    db_path = temp_dir / "runtime-floor-display.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Floor Display Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-floor",
        location="Runtime Lobby",
    )
    elevator.rois = [
        ROIPosition(
            x=12,
            y=16,
            width=22,
            height=18,
            type="floor_display",
            name="Floor Display ROI",
        )
    ]
    elevator_service.update_elevator(elevator)

    captured = {}

    class FakeMonitor:
        def __init__(self, config):
            captured["config"] = config

        def set_door_roi(self, *args, **kwargs):
            return None

        def add_mask_roi(self, *args, **kwargs):
            return None

        def set_detection_roi(self, *args, **kwargs):
            return None

        def set_floor_display_roi(self, x, y, width, height):
            captured["floor_display_roi"] = (x, y, width, height)

        def register_callback(self, *args, **kwargs):
            return None

        def connect(self):
            return True

        def start(self):
            return None

        def is_running(self):
            return True

    monkeypatch.setattr("backend.services.elevator_service.ElevatorMonitor", FakeMonitor)

    try:
        assert elevator_service.start_monitor(elevator.id) is True
        assert captured["floor_display_roi"] == (12, 16, 22, 18)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_update_elevator_rescales_roi_before_stamping_runtime_frame_shape():
    temp_dir = make_test_dir("runtime-roi-frame-shape")
    db_path = temp_dir / "runtime-roi-frame-shape.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="ROI Frame Shape Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-roi",
        location="Runtime Lobby",
    )
    elevator.rois = [
        ROIPosition(
            x=100,
            y=50,
            width=200,
            height=100,
            type="door",
            name="Door ROI",
            frame_width=960,
            frame_height=540,
        )
    ]

    class FakeMonitor:
        def get_frame_shape(self):
            return {"width": 1920, "height": 1080}

        def apply_elevator_settings(self, elevator):
            self.elevator = elevator

    elevator_service._monitors[elevator.id] = FakeMonitor()

    try:
        elevator_service.update_elevator(elevator)
        saved = elevator_service.get_elevator(elevator.id)
        roi = saved.rois[0]

        assert (roi.x, roi.y, roi.width, roi.height) == (200, 100, 400, 200)
        assert roi.frame_width == 1920
        assert roi.frame_height == 1080
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_start_monitor_passes_camera_vendor_and_model_into_monitor_config(monkeypatch):
    temp_dir = make_test_dir("runtime-camera-meta")
    db_path = temp_dir / "runtime-camera-meta.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Ezviz Elevator",
        rtsp_url="rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
        location="Runtime Lobby",
        camera_vendor="ezviz",
        camera_model="CS-H4-V201-1H3WKFL",
    )

    captured = {}

    class FakeMonitor:
        def __init__(self, config):
            captured["camera_vendor"] = config.camera_vendor
            captured["camera_model"] = config.camera_model

        def set_door_roi(self, *args, **kwargs):
            return None

        def add_mask_roi(self, *args, **kwargs):
            return None

        def set_detection_roi(self, *args, **kwargs):
            return None

        def register_callback(self, *args, **kwargs):
            return None

        def connect(self):
            return True

        def start(self):
            return None

        def is_running(self):
            return True

    monkeypatch.setattr("backend.services.elevator_service.ElevatorMonitor", FakeMonitor)

    try:
        assert elevator_service.start_monitor(elevator.id) is True
        assert captured["camera_vendor"] == "ezviz"
        assert captured["camera_model"] == "CS-H4-V201-1H3WKFL"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_service_uses_effective_online_truth_for_status():
    temp_dir = make_test_dir("runtime-status")
    db_path = temp_dir / "runtime-status.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Status Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/status",
        location="Status Lobby",
    )

    class FakeMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            return {
                "is_running": True,
                "is_connected": False,
                "latest_frame_available": False,
                "stream_state": "stale",
                "effective_online": False,
            }

        def get_status(self):
            return {"fps": 0}

        def get_latest_stats(self):
            return {}

    elevator_service._monitors[elevator.id] = FakeMonitor()

    try:
        assert elevator_service.is_monitor_running(elevator.id) is False
        statuses = elevator_service.get_all_status()
        target = next(item for item in statuses if item["id"] == elevator.id)
        assert target["is_online"] is False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_service_exposes_floor_display_signal_in_status():
    temp_dir = make_test_dir("runtime-floor-display-status")
    db_path = temp_dir / "runtime-floor-display-status.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Floor Display Status Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-floor-status",
        location="Runtime Lobby",
    )

    class FakeMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            return {
                "is_running": True,
                "is_connected": True,
                "latest_frame_available": True,
                "stream_state": "streaming",
                "effective_online": True,
            }

        def get_status(self):
            return {"fps": 2}

        def get_latest_stats(self):
            return {
                "door": {"is_open": False, "variance": 120.0},
                "motion": {"is_running": False, "flow_mag": 0.05},
                "floor_display": {
                    "visible": True,
                    "changed_recently": False,
                    "stable_seconds": 4.2,
                },
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    try:
        statuses = elevator_service.get_all_status()
        target = next(item for item in statuses if item["id"] == elevator.id)
        assert target["detection"]["floor_display"]["visible"] is True
        assert target["detection"]["floor_display"]["stable_seconds"] == 4.2
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_status_listing_uses_cached_monitor_state_without_calling_live_diagnostics():
    temp_dir = make_test_dir("runtime-status-cache")
    db_path = temp_dir / "runtime-status-cache.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Cached Status Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/cached-status",
        location="Cached Lobby",
    )

    class PoisonLiveMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            raise AssertionError("status listing should not call live diagnostics")

        def get_status(self):
            raise AssertionError("status listing should not call live status")

        def get_latest_stats(self):
            raise AssertionError("status listing should not call live stats")

    elevator_service._monitors[elevator.id] = PoisonLiveMonitor()
    elevator_service._monitor_status_cache[elevator.id] = {
        "effective_online": True,
        "fps": 4,
        "detection": {
            "door_open": False,
            "variance": 88.0,
            "moving": False,
            "flow_mag": 0.02,
            "floor_display": {"visible": True, "stable_seconds": 6.0},
        },
        "updated_at": real_datetime(2026, 5, 19, 9, 30, 0),
    }

    try:
        statuses = elevator_service.get_all_status()
        target = next(item for item in statuses if item["id"] == elevator.id)
        assert target["is_online"] is True
        assert target["fps"] == 4
        assert target["detection"]["door_open"] is False
        assert target["detection"]["floor_display"]["stable_seconds"] == 6.0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_is_monitor_running_uses_cached_status_when_available():
    temp_dir = make_test_dir("runtime-running-cache")
    db_path = temp_dir / "runtime-running-cache.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Cached Running Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/cached-running",
        location="Cached Lobby",
    )

    class PoisonDiagnosticsMonitor:
        def is_running(self):
            return True

        def get_diagnostics(self):
            raise AssertionError("cached online check should not call live diagnostics")

    elevator_service._monitors[elevator.id] = PoisonDiagnosticsMonitor()
    elevator_service._monitor_status_cache[elevator.id] = {
        "effective_online": True,
        "stream_state": "streaming",
        "latest_frame_available": True,
        "updated_at": real_datetime(2026, 5, 19, 9, 45, 0),
    }

    try:
        assert elevator_service.is_monitor_running(elevator.id) is True
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_alarm_handler_queues_evidence_and_work_order_without_blocking_callback():
    temp_dir = make_test_dir("alarm-post-processing-queue")
    db_path = temp_dir / "alarm-post-processing-queue.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Queued Alarm Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/queued-alarm",
        location="Queued Lobby",
    )
    emitted = []
    snapshots = []
    work_orders = []
    elevator_service.register_callback("on_alarm", lambda alarm: emitted.append(alarm))

    def slow_attach(alarm, alarm_type):
        snapshots.append((alarm.id, alarm_type))
        time.sleep(0.2)

    def fake_create_work_order(alarm, assignee=None, request=None):
        work_orders.append((alarm.id, assignee, request))
        return None

    elevator_service._attach_alarm_snapshot = slow_attach
    elevator_service.work_order_service.create_work_order = fake_create_work_order

    try:
        started_at = time.perf_counter()
        elevator_service._handle_door_cycle(
            type("Context", (), {"elevator_id": elevator.id})(),
            cycle_count=3,
            window_seconds=120,
            threshold=3,
        )
        elapsed = time.perf_counter() - started_at

        assert elapsed < 0.1
        assert len(emitted) == 1
        assert snapshots == []
        assert work_orders == []

        assert elevator_service.process_pending_alarm_jobs(limit=1) == 1
        assert snapshots == [(emitted[0].id, AlarmType.DOOR_CYCLE)]
        assert work_orders == [(emitted[0].id, None, None)]
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_service_marks_live_stats_with_runtime_metadata():
    temp_dir = make_test_dir("runtime-live-stats")
    db_path = temp_dir / "runtime-live-stats.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Runtime Live Stats Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-live-stats",
        location="Runtime Lobby",
    )

    class FakeMonitor:
        def get_latest_stats(self):
            return {
                "door": {"is_open": False, "variance": 100.0},
                "motion": {"is_running": False, "flow_mag": 0.0},
                "state": {"fps": 3},
            }

        def get_diagnostics(self):
            return {
                "stream_state": "streaming",
                "first_frame_received": True,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    try:
        stats = elevator_service.get_elevator_stats(elevator.id)
        assert stats["stats_recovered"] is False
        assert stats["stats_state"] == "live"
        assert stats["state"]["fps"] == 3
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_service_exposes_runtime_fps_when_latest_stats_omit_it():
    temp_dir = make_test_dir("runtime-live-fps")
    db_path = temp_dir / "runtime-live-fps.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Runtime FPS Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-live-fps",
        location="Runtime Lobby",
    )

    class FakeMonitor:
        def get_latest_stats(self):
            return {
                "door": {"is_open": False, "variance": 100.0},
                "motion": {"is_running": False, "flow_mag": 0.0},
                "state": {"state": "IDLE"},
            }

        def get_status(self):
            return {"fps": 11}

    elevator_service._monitors[elevator.id] = FakeMonitor()

    try:
        stats = elevator_service.get_elevator_stats(elevator.id)
        assert stats["stats_recovered"] is False
        assert stats["stats_state"] == "live"
        assert stats["fps"] == 11
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_elevator_service_returns_recovered_stats_during_monitor_warmup():
    temp_dir = make_test_dir("runtime-recovered-stats")
    db_path = temp_dir / "runtime-recovered-stats.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Runtime Recovered Stats Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime-recovered-stats",
        location="Runtime Lobby",
    )
    elevator_service._latest_stats_cache[elevator.id] = {
        "stats": {
            "door": {"is_open": True, "variance": 160.0},
            "motion": {"is_running": False, "flow_mag": 0.0},
            "state": {"fps": 2},
        },
        "updated_at": real_datetime(2026, 4, 22, 11, 30, 0),
    }

    class FakeMonitor:
        def get_latest_stats(self):
            return {}

        def get_diagnostics(self):
            return {
                "stream_state": "waiting_for_frame",
                "first_frame_received": False,
            }

    elevator_service._monitors[elevator.id] = FakeMonitor()

    try:
        stats = elevator_service.get_elevator_stats(elevator.id)
        assert stats["stats_recovered"] is True
        assert stats["stats_state"] == "warming_up"
        assert stats["door"]["is_open"] is True
        assert stats["state"]["fps"] == 2
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_alarm_post_processing_marks_alarm_failed_when_queue_is_full():
    temp_dir = make_test_dir("alarm-post-processing-queue-full")
    db_path = temp_dir / "alarm-post-processing-queue-full.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Queue Full Alarm Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/queue-full-alarm",
        location="Queue Full Lobby",
    )
    alarm = alarm_service.create_door_block_alarm(elevator)
    elevator_service._alarm_post_queue_maxsize = 1
    elevator_service._alarm_post_queue = queue.Queue(maxsize=1)
    elevator_service._alarm_post_queue.put_nowait({"alarm": object()})

    try:
        started_at = time.perf_counter()
        elevator_service._enqueue_alarm_post_processing(alarm, AlarmType.DOOR_BLOCK, elevator)
        elapsed = time.perf_counter() - started_at

        persisted = alarm_service.alarm_repository.get(alarm.id)
        post_processing = persisted.extra_data["post_processing"]
        assert elapsed < 0.1
        assert elevator_service._alarm_post_queue.qsize() == 1
        assert post_processing["status"] == "failed"
        assert post_processing["error"] == "post_processing_queue_full"
        assert post_processing["queue_maxsize"] == 1
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_alarm_service_persists_created_alarm_when_event_queue_is_full():
    temp_dir = make_test_dir("alarm-event-queue-full-create")
    db_path = temp_dir / "alarm-event-queue-full-create.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Full Event Queue Create Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/full-event-queue-create",
        location="Full Event Queue Lobby",
    )
    alarm_service._alarm_queue_maxsize = 1
    alarm_service._alarm_queue = queue.Queue(maxsize=1)
    alarm_service._alarm_queue.put_nowait(object())
    events = []
    alarm_service.subscribe("created", lambda event: events.append(event))

    try:
        alarm = alarm_service.create_trap_alarm(elevator)
        persisted = alarm_service.alarm_repository.get(alarm.id)

        assert persisted is not None
        assert persisted.id == alarm.id
        assert alarm_service._alarm_queue.qsize() == 1
        assert alarm_service._alarm_queue_overflow_count == 1
        assert [event.alarm.id for event in events] == [alarm.id]
        assert any(item.id == alarm.id for item in alarm_service.get_active_alarms())
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_alarm_service_persists_location_update_when_event_queue_is_full():
    temp_dir = make_test_dir("alarm-event-queue-full-location")
    db_path = temp_dir / "alarm-event-queue-full-location.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    elevator_service = ElevatorService(db_service, alarm_service)
    elevator = elevator_service.create_elevator(
        name="Full Event Queue Location Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/full-event-queue-location",
        location="Full Event Queue Lobby",
    )
    alarm_service._alarm_queue_maxsize = 1
    alarm_service._alarm_queue = queue.Queue(maxsize=1)
    alarm_service._alarm_queue.put_nowait(object())
    alarm = alarm_service.create_trap_alarm(elevator)

    try:
        alarm_service.update_alarm_location(alarm.id, latitude=31.2304, longitude=121.4737)
        persisted = alarm_service.alarm_repository.get(alarm.id)
        location = persisted.extra_data["location"]

        assert alarm_service._alarm_queue.qsize() == 1
        assert alarm_service._alarm_queue_overflow_count == 2
        assert location["latitude"] == 31.2304
        assert location["longitude"] == 121.4737
        assert location["updated_at"]
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_alarm_event_process_loop_keeps_running_after_event_exception():
    temp_dir = make_test_dir("alarm-event-loop-exception")
    db_path = temp_dir / "alarm-event-loop-exception.db"
    db_service = DatabaseService(str(db_path))
    alarm_service = AlarmService(db_service)
    handled = []

    def fake_handle(event):
        handled.append(event.event_type)
        if event.event_type == "broken":
            raise RuntimeError("synthetic alarm event failure")
        alarm_service._processing = False

    alarm_service._handle_alarm_event = fake_handle
    alarm_service._alarm_queue.put_nowait(type("Event", (), {"event_type": "broken"})())
    alarm_service._alarm_queue.put_nowait(type("Event", (), {"event_type": "next"})())
    alarm_service._processing = True

    try:
        alarm_service._process_loop()

        assert handled == ["broken", "next"]
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_monitor_reports_frozen_frame_suspicion_after_long_duplicate_streak(monkeypatch):
    class FakeDateTime:
        current = real_datetime(2026, 4, 16, 10, 0, 0)

        @classmethod
        def now(cls):
            return cls.current

    monkeypatch.setattr("backend.core.elevator_monitor.datetime", FakeDateTime)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/frozen"))
    monitor._is_running = True
    monitor._is_connected = True
    monitor._frozen_repeat_count_threshold = 3
    monitor._frozen_repeat_seconds_threshold = 2.0

    repeated_frame = np.zeros((48, 64, 3), dtype=np.uint8)

    monitor._handle_frame_success(repeated_frame)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(repeated_frame)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(repeated_frame)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(repeated_frame)

    diagnostics = monitor.get_diagnostics()

    assert diagnostics["stream_state"] == "frozen_suspected"
    assert diagnostics["frozen_frame_suspected"] is True
    assert diagnostics["frame_repeat_count"] == 3
    assert diagnostics["frame_repeat_seconds"] == 3.0
    assert diagnostics["latest_frame_available"] is True
    assert diagnostics["effective_online"] is True


def test_monitor_clears_frozen_frame_suspicion_after_frame_changes(monkeypatch):
    class FakeDateTime:
        current = real_datetime(2026, 4, 16, 11, 0, 0)

        @classmethod
        def now(cls):
            return cls.current

    monkeypatch.setattr("backend.core.elevator_monitor.datetime", FakeDateTime)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/frozen-recover"))
    monitor._is_running = True
    monitor._is_connected = True
    monitor._frozen_repeat_count_threshold = 2
    monitor._frozen_repeat_seconds_threshold = 1.0

    repeated_frame = np.zeros((48, 64, 3), dtype=np.uint8)
    recovered_frame = repeated_frame.copy()
    recovered_frame[0, 0] = [255, 255, 255]

    monitor._handle_frame_success(repeated_frame)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(repeated_frame)
    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(repeated_frame)

    suspected = monitor.get_diagnostics()
    assert suspected["frozen_frame_suspected"] is True

    FakeDateTime.current += timedelta(seconds=1)
    monitor._handle_frame_success(recovered_frame)

    recovered = monitor.get_diagnostics()

    assert recovered["stream_state"] == "streaming"
    assert recovered["frozen_frame_suspected"] is False
    assert recovered["frame_repeat_count"] == 0
    assert recovered["frame_repeat_seconds"] == 0.0


def test_state_machine_door_block_timer_accumulates_real_seconds():
    machine = StateMachine(
        elevator_id="door-timer",
        config=StateConfig(
            door_block_time=5,
            consecutive_frames=1,
        ),
    )
    events = []
    machine.register_callback("on_door_block", lambda *_args, **_kwargs: events.append("door_block"))

    machine.process_frame(is_door_open=True, is_moving=False, has_people=False, delta_seconds=2.0)
    machine.process_frame(is_door_open=True, is_moving=False, has_people=False, delta_seconds=2.0)
    assert events == []

    machine.process_frame(is_door_open=True, is_moving=False, has_people=False, delta_seconds=1.2)
    assert events == ["door_block"]


def test_state_machine_ignores_non_person_and_uncertain_for_trap_detection():
    machine = StateMachine(
        elevator_id="occupancy-state",
        config=StateConfig(
            suspect_threshold=5,
            consecutive_frames=1,
        ),
    )

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="removed_state",
        delta_seconds=2.0,
    )
    assert machine.context.state == ElevatorState.IDLE

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        delta_seconds=2.0,
    )
    assert machine.context.state == ElevatorState.IDLE

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        occupancy_state="person",
        delta_seconds=1.0,
    )
    assert machine.context.state == ElevatorState.SUSPECT


def test_state_machine_keeps_sustained_uncertain_occupancy_out_of_suspect():
    machine = StateMachine(
        elevator_id="sustained-uncertain",
        config=StateConfig(
            suspect_threshold=5,
            consecutive_frames=1,
            uncertain_occupancy_confirm_time=2.0,
        ),
    )

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        delta_seconds=1.0,
    )
    assert machine.context.state == ElevatorState.IDLE

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        delta_seconds=1.1,
    )

    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.uncertain_occupancy_timer == 2.0


def test_state_machine_clears_suspect_when_explicit_occupancy_reports_no_person():
    machine = StateMachine(
        elevator_id="uncertain-to-removed-state",
        config=StateConfig(
            suspect_threshold=5,
            consecutive_frames=1,
            uncertain_occupancy_confirm_time=2.0,
            people_absence_grace_time=0.0,
        ),
    )

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        occupancy_state="person",
        delta_seconds=1.0,
    )
    assert machine.context.state == ElevatorState.SUSPECT

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="removed_state",
        delta_seconds=1.0,
    )

    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.trap_timer == 0.0


def test_state_machine_never_alarms_from_sustained_uncertain_occupancy():
    machine = StateMachine(
        elevator_id="uncertain-alarm",
        config=StateConfig(
            suspect_threshold=4,
            consecutive_frames=1,
            people_absence_grace_time=1.0,
            uncertain_occupancy_confirm_time=2.0,
        ),
    )
    alarms = []
    machine.register_callback("on_alarm", lambda *_args, **_kwargs: alarms.append("trap"))

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        delta_seconds=2.1,
    )
    assert machine.context.state == ElevatorState.IDLE

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        delta_seconds=4.0,
    )

    assert machine.context.state == ElevatorState.IDLE
    assert alarms == []


def test_state_machine_keeps_suspect_timer_through_brief_people_detection_dropout():
    machine = StateMachine(
        elevator_id="trap-dropout-grace",
        config=StateConfig(
            suspect_threshold=5,
            consecutive_frames=1,
            people_absence_grace_time=2.0,
        ),
    )
    alarms = []
    machine.register_callback("on_alarm", lambda *_args, **_kwargs: alarms.append("trap"))

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        occupancy_state="person",
        delta_seconds=1.0,
    )
    assert machine.context.state == ElevatorState.SUSPECT

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="uncertain",
        delta_seconds=1.0,
    )
    assert machine.context.state == ElevatorState.SUSPECT
    assert machine.context.trap_timer == 0.0

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        occupancy_state="person",
        delta_seconds=5.0,
    )

    assert machine.context.state == ElevatorState.ALARM
    assert alarms == ["trap"]


def test_state_machine_resets_suspect_after_people_dropout_exceeds_grace():
    machine = StateMachine(
        elevator_id="trap-dropout-timeout",
        config=StateConfig(
            suspect_threshold=5,
            consecutive_frames=1,
            people_absence_grace_time=2.0,
        ),
    )

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=True,
        occupancy_state="person",
        delta_seconds=1.0,
    )
    assert machine.context.state == ElevatorState.SUSPECT

    machine.process_frame(
        is_door_open=False,
        is_moving=False,
        has_people=False,
        occupancy_state="none",
        delta_seconds=2.5,
    )

    assert machine.context.state == ElevatorState.IDLE
    assert machine.context.trap_timer == 0.0


def test_state_machine_emits_door_cycle_when_door_repeats_open_close():
    machine = StateMachine(
        elevator_id="door-cycle",
        config=StateConfig(
            consecutive_frames=1,
            door_stable_time=0,
            door_cycle_window_seconds=20,
            door_cycle_count_threshold=3,
            door_cycle_cooldown=120,
        ),
    )
    events = []
    machine.register_callback(
        "on_door_cycle",
        lambda *_args, **kwargs: events.append(kwargs.get("cycle_count")),
    )

    for is_open in [True, False, True, False, True, False]:
        machine.process_frame(
            is_door_open=is_open,
            is_moving=False,
            has_people=False,
            delta_seconds=2.0,
        )

    assert events == [3]


def test_state_machine_legacy_boolean_door_cycles_require_three_complete_cycles():
    machine = StateMachine(
        elevator_id="door-cycle-stable-close",
        config=StateConfig(
            consecutive_frames=1,
            door_stable_time=3,
            door_cycle_window_seconds=20,
            door_cycle_count_threshold=3,
            door_cycle_cooldown=120,
        ),
    )
    events = []
    machine.register_callback(
        "on_door_cycle",
        lambda *_args, **kwargs: events.append(kwargs.get("cycle_count")),
    )

    for is_open in [True, False, True, False]:
        machine.process_frame(
            is_door_open=is_open,
            is_moving=False,
            has_people=False,
            delta_seconds=0.5,
        )

    assert events == []

    machine.process_frame(is_door_open=True, is_moving=False, has_people=False, delta_seconds=1.0)
    machine.process_frame(is_door_open=False, is_moving=False, has_people=False, delta_seconds=1.0)

    assert events == [3]


def test_state_machine_can_suppress_door_cycle_when_stream_is_unhealthy():
    machine = StateMachine(
        elevator_id="door-cycle-stream-health",
        config=StateConfig(
            consecutive_frames=1,
            door_stable_time=0,
            door_cycle_window_seconds=20,
            door_cycle_count_threshold=3,
        ),
    )
    events = []
    machine.register_callback("on_door_cycle", lambda *_args, **kwargs: events.append(kwargs))

    for is_open in [True, False, True, False, True]:
        machine.process_frame(
            is_door_open=is_open,
            is_moving=False,
            has_people=False,
            delta_seconds=1.0,
            door_cycle_suppressed=True,
        )

    assert events == []


def test_state_machine_unlocks_door_after_real_stable_seconds():
    machine = StateMachine(
        elevator_id="door-stable",
        config=StateConfig(
            door_stable_time=3,
            consecutive_frames=1,
        ),
    )

    machine.process_frame(is_door_open=True, is_moving=False, has_people=False, delta_seconds=0.5)
    assert machine.context.is_door_locked is True

    machine.process_frame(is_door_open=False, is_moving=False, has_people=False, delta_seconds=1.4)
    assert machine.context.is_door_locked is True

    machine.process_frame(is_door_open=False, is_moving=False, has_people=False, delta_seconds=1.7)
    assert machine.context.is_door_locked is False


def test_monitor_process_frame_passes_elapsed_seconds_to_state_machine(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame = np.zeros((32, 32, 3), dtype=np.uint8)
    captured = {}

    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.0, "is_running": False}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)

    def fake_process_frame(*, is_door_open, is_moving, has_people, delta_seconds):
        captured["delta_seconds"] = delta_seconds
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)

    monotonic_values = iter([100.0, 102.4])
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: next(monotonic_values))

    monitor._process_frame(frame)
    monitor._process_frame(frame)

    assert captured["delta_seconds"] == 2.4


def test_monitor_keeps_door_open_state_after_same_roi_repeats(monkeypatch):
    monitor = ElevatorMonitor(
        ElevatorConfig(
            door_consecutive_frames=2,
            door_variance_threshold=200.0,
        )
    )
    frame = np.zeros((48, 48, 3), dtype=np.uint8)
    frame[8:32, 8:20] = [0, 0, 0]
    frame[8:32, 20:32] = [255, 255, 255]
    monitor.set_door_roi(8, 8, 24, 24)
    observed = []

    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.0, "is_running": False, "confidence": 0.8}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)

    def fake_process_frame(*, is_door_open, is_moving, has_people, delta_seconds):
        observed.append(is_door_open)
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)
    monotonic_values = iter([100.0, 101.0])
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: next(monotonic_values))

    monitor._process_frame(frame)
    monitor._process_frame(frame)

    assert observed == [False, True]
    assert monitor.get_latest_stats()["door"]["is_open"] is True


def test_ezviz_rtsp_prefers_ffmpeg_tcp_capture(monkeypatch):
    calls = []

    class FakeCapture:
        def __init__(self, opened=True):
            self._opened = opened

        def isOpened(self):
            return self._opened

        def set(self, *_args, **_kwargs):
            return True

        def get(self, prop):
            if prop == 3:
                return 1280
            if prop == 4:
                return 720
            return 0

        def release(self):
            return None

    def fake_video_capture(*args):
        calls.append(
            {
                "args": args,
                "ffmpeg_options": __import__("os").environ.get("OPENCV_FFMPEG_CAPTURE_OPTIONS"),
            }
        )
        return FakeCapture(opened=True)

    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", fake_video_capture)

    monitor = ElevatorMonitor(
        ElevatorConfig(
            rtsp_url="rtsp://admin:pass@192.168.1.24:554/Streaming/Channels/101",
            camera_vendor="ezviz",
            camera_model="CS-H4-V201-1H3WKFL",
        )
    )

    assert monitor.connect() is True
    assert len(calls) >= 1
    assert len(calls[0]["args"]) >= 2
    assert calls[0]["args"][1] == getattr(__import__("cv2"), "CAP_FFMPEG")
    assert "rtsp_transport;tcp" in (calls[0]["ffmpeg_options"] or "")


def test_rtsp_capture_sets_open_timeouts_before_stream_open(monkeypatch):
    calls = []
    frame = np.zeros((24, 32, 3), dtype=np.uint8)

    def fake_video_capture(*args):
        calls.append(args)
        return FakeWarmupCapture([(True, frame)], width=32, height=24)

    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", fake_video_capture)

    monitor = ElevatorMonitor(
        ElevatorConfig(
            rtsp_url="rtsp://127.0.0.1:8554/test",
            capture_open_timeout_msec=2500,
            capture_read_timeout_msec=1200,
        )
    )

    assert monitor.connect() is True
    first_args = calls[0]
    cv2 = __import__("cv2")
    assert first_args[0] == "rtsp://127.0.0.1:8554/test"
    assert first_args[1] == getattr(cv2, "CAP_FFMPEG")
    params = first_args[2]
    assert params[params.index(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC) + 1] == 2500
    assert params[params.index(cv2.CAP_PROP_READ_TIMEOUT_MSEC) + 1] == 1200


def test_rtsp_capture_does_not_try_slow_generic_backend_after_ffmpeg_failure(monkeypatch):
    calls = []

    class ClosedCapture:
        def isOpened(self):
            return False

        def release(self):
            return None

    def fake_video_capture(*args):
        calls.append(args)
        return ClosedCapture()

    monkeypatch.setattr("backend.core.elevator_monitor.cv2.VideoCapture", fake_video_capture)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/test"))

    assert monitor.connect() is False
    assert len(calls) == 1
    assert calls[0][1] == getattr(__import__("cv2"), "CAP_FFMPEG")


def test_monitor_motion_mask_excludes_detection_roi(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame = np.zeros((40, 50, 3), dtype=np.uint8)
    monitor.set_detection_roi(10, 12, 8, 6)
    captured = {}

    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(
        monitor.motion_detector,
        "set_mask",
        lambda mask: captured.setdefault("mask", mask.copy()),
    )
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.0, "is_running": False}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)
    monkeypatch.setattr(
        monitor.state_machine,
        "process_frame",
        lambda **_kwargs: monitor.state_machine.context,
    )
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: 100.0)

    monitor._process_frame(frame)

    mask = captured["mask"]
    assert np.all(mask[12:18, 10:18] == 0)


def test_adaptive_door_detector_keeps_threshold_stable_outside_calibration():
    detector = AdaptiveDoorDetector(
        roi=DoorROI(x=0, y=0, width=20, height=20),
        variance_threshold=500.0,
    )
    frame = np.zeros((24, 24, 3), dtype=np.uint8)

    for _ in range(35):
        detector.detect(frame, calibrate=False)

    assert detector.variance_threshold == 500.0
    assert detector.get_calibration_status()["is_calibrated"] is False


def test_adaptive_door_detector_updates_threshold_during_calibration():
    detector = AdaptiveDoorDetector(
        roi=DoorROI(x=0, y=0, width=20, height=20),
        variance_threshold=500.0,
    )
    frame = np.zeros((24, 24, 3), dtype=np.uint8)

    for _ in range(35):
        detector.detect(frame, calibrate=True)

    assert detector.variance_threshold == 200
    assert detector.get_calibration_status()["is_calibrated"] is True


def test_adaptive_door_detector_uses_hysteresis_before_closing():
    detector = AdaptiveDoorDetector(
        roi=DoorROI(x=0, y=0, width=20, height=20),
        variance_threshold=500.0,
        consecutive_frames=2,
    )
    open_frame = np.zeros((24, 24, 3), dtype=np.uint8)
    open_frame[:10, :20] = [255, 255, 255]
    near_threshold_frame = np.zeros((24, 24, 3), dtype=np.uint8)
    near_threshold_frame[:10, :20] = [40, 40, 40]

    detector.detect(open_frame)
    is_open, _ = detector.detect(open_frame)
    assert is_open is True

    detector.detect(near_threshold_frame)
    is_open, _ = detector.detect(near_threshold_frame)

    assert is_open is True


def test_adaptive_door_detector_closes_below_hysteresis_threshold():
    detector = AdaptiveDoorDetector(
        roi=DoorROI(x=0, y=0, width=20, height=20),
        variance_threshold=500.0,
        consecutive_frames=2,
    )
    open_frame = np.zeros((24, 24, 3), dtype=np.uint8)
    open_frame[:10, :20] = [255, 255, 255]
    closed_frame = np.zeros((24, 24, 3), dtype=np.uint8)

    detector.detect(open_frame)
    assert detector.detect(open_frame)[0] is True

    detector.detect(closed_frame)
    is_open, _ = detector.detect(closed_frame)

    assert is_open is False


def test_monitor_people_scoring_rejects_flat_empty_roi():
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.set_detection_roi(4, 4, 24, 24)
    frame = np.full((40, 40, 3), fill_value=32, dtype=np.uint8)

    score = monitor._score_people(frame)

    assert score["detected"] is False
    assert score["confidence"] < 0.2
    assert score["features"]["std"] == 0.0


def test_monitor_people_scoring_rejects_textured_empty_roi():
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.set_detection_roi(4, 4, 24, 24)
    frame = np.full((40, 40, 3), fill_value=32, dtype=np.uint8)
    frame[4:28, 4:28] = 220
    frame[8:24:2, 8:24] = 20
    frame[8:24, 8:24:2] = 20

    score = monitor._score_people(frame)

    assert score["state"] == "unknown"
    assert score["reason"] == "person_model_disabled"
    assert score["detected"] is False
    assert score["confidence"] < 0.45


def test_monitor_process_frame_reports_occupancy_state(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.set_detection_roi(4, 4, 24, 24)
    frame = np.full((40, 40, 3), fill_value=32, dtype=np.uint8)
    frame[4:28, 4:28] = 220
    frame[8:24:2, 8:24] = 20
    frame[8:24, 8:24:2] = 20

    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.0, "is_running": False, "confidence": 0.8}),
    )
    monkeypatch.setattr(
        monitor.state_machine,
        "process_frame",
        lambda **_kwargs: monitor.state_machine.context,
    )
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: 100.0)

    monitor._process_frame(frame)

    people_stats = monitor.get_latest_stats()["people"]
    occupancy_stats = monitor.get_latest_stats()["occupancy"]
    assert people_stats["detected"] is False
    assert occupancy_stats["state"] == "unknown"
    assert occupancy_stats["detected"] is False


def test_monitor_roi_health_reports_missing_and_out_of_frame_regions():
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.roi_manager.set_frame_shape(80, 100)
    monitor.set_door_roi(10, 10, 20, 30)
    monitor.set_detection_roi(120, 20, 30, 30)

    diagnostics = monitor.get_diagnostics()
    roi_health = diagnostics["roi_health"]

    assert roi_health["frame_shape"] == {"height": 80, "width": 100}
    assert roi_health["status"] == "invalid"
    assert roi_health["missing_required"] == []
    assert "floor_display" in roi_health["missing_optional"]
    assert roi_health["issues"][0]["code"] == "roi_out_of_frame"
    assert roi_health["issues"][0]["type"] == "detection"


def test_monitor_roi_health_reports_missing_detection_roi():
    monitor = ElevatorMonitor(ElevatorConfig())
    monitor.roi_manager.set_frame_shape(80, 100)
    monitor.set_door_roi(10, 10, 20, 30)

    roi_health = monitor.get_diagnostics()["roi_health"]

    assert roi_health["status"] == "invalid"
    assert "detection" in roi_health["missing_required"]
    assert any(issue["code"] == "detection_roi_missing" for issue in roi_health["issues"])


def test_process_loop_skips_detection_when_stream_marked_unhealthy(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame = np.full((40, 40, 3), fill_value=20, dtype=np.uint8)
    monitor._capture = FakeWarmupCapture([(True, frame)], width=40, height=40)
    monitor._is_running = True
    monitor._is_connected = True
    monitor._stream_state = "frozen_suspected"
    monitor._frozen_frame_suspected = True

    processed = {"count": 0}

    def fake_process_frame(_frame):
        processed["count"] += 1
        monitor._is_running = False

    monkeypatch.setattr(monitor, "_process_frame", fake_process_frame)
    monkeypatch.setattr(monitor, "_ensure_freshness", lambda: None)
    monkeypatch.setattr(monitor, "_handle_frame_success", lambda _frame: None)
    monkeypatch.setattr(monitor, "_should_process", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(time, "sleep", lambda *_args, **_kwargs: setattr(monitor, "_is_running", False))

    monitor._process_loop()

    assert processed["count"] == 0


def test_monitor_process_frame_reports_door_diagnostics(monkeypatch):
    monitor = ElevatorMonitor(
        ElevatorConfig(
            door_variance_threshold=500.0,
            door_consecutive_frames=2,
        )
    )
    monitor.set_door_roi(4, 4, 24, 24)
    frame = np.zeros((40, 40, 3), dtype=np.uint8)
    frame[4:16, 4:28] = [255, 255, 255]

    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.0, "is_running": False, "confidence": 0.8}),
    )
    monkeypatch.setattr(
        monitor.state_machine,
        "process_frame",
        lambda **_kwargs: monitor.state_machine.context,
    )
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: 100.0)

    monitor._process_frame(frame)

    door_stats = monitor.get_latest_stats()["door"]
    assert door_stats["threshold"] == 500.0
    assert door_stats["close_threshold"] == 375.0
    assert door_stats["consecutive_open"] >= 1
    assert "consecutive_closed" in door_stats
    assert door_stats["calibration"]["current_threshold"] == 500.0


def test_monitor_reports_floor_display_signal(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame_a = np.zeros((48, 64, 3), dtype=np.uint8)
    frame_b = frame_a.copy()
    frame_b[8:20, 10:22] = [255, 255, 255]
    captured = {}

    monitor.set_floor_display_roi(8, 10, 16, 16)
    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.0, "is_running": False}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)

    def fake_process_frame(*, is_door_open, is_moving, has_people, delta_seconds):
        captured["is_moving"] = is_moving
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)
    monotonic_values = iter([100.0, 100.6, 101.2, 101.8])
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: next(monotonic_values))

    monitor._process_frame(frame_a)
    monitor._process_frame(frame_b)

    floor_stats = monitor.get_latest_stats()["floor_display"]
    assert floor_stats["visible"] is True
    assert floor_stats["changed"] is True
    assert floor_stats["changed_recently"] is True
    assert floor_stats["stable_seconds"] == 0.0


def test_floor_display_stability_can_suppress_false_motion(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    frame[8:20, 10:22] = [255, 255, 255]
    captured = []

    monitor.set_floor_display_roi(8, 10, 16, 16)
    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (True, {"flow_mag": 0.8, "is_running": True, "confidence": 0.4}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)

    def fake_process_frame(*, is_door_open, is_moving, has_people, delta_seconds):
        captured.append(is_moving)
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)
    monotonic_values = iter([100.0, 101.1, 102.2])
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: next(monotonic_values))

    monitor._process_frame(frame)
    monitor._process_frame(frame)
    monitor._process_frame(frame)

    assert captured[-1] is False
    assert monitor.get_latest_stats()["floor_display"]["stable_seconds"] >= 2.0
    assert monitor.get_latest_stats()["floor_display"]["stable_stop_seconds"] == 2.0


def test_floor_display_stability_uses_configured_stop_seconds(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig(floor_display_stable_stop_seconds=3.0))
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    frame[8:20, 10:22] = [255, 255, 255]
    captured = []

    monitor.set_floor_display_roi(8, 10, 16, 16)
    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (True, {"flow_mag": 0.8, "is_running": True, "confidence": 0.4}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)

    def fake_process_frame(*, is_door_open, is_moving, has_people, delta_seconds):
        captured.append(is_moving)
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)
    monotonic_values = iter([100.0, 101.1, 102.2])
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: next(monotonic_values))

    monitor._process_frame(frame)
    monitor._process_frame(frame)
    monitor._process_frame(frame)

    assert captured[-2] is False
    assert captured[-1] is False
    assert monitor.get_latest_stats()["floor_display"]["stable_stop_seconds"] == 3.0


def test_floor_display_change_can_support_motion_when_flow_is_low(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame_a = np.zeros((48, 64, 3), dtype=np.uint8)
    frame_a[8:20, 10:22] = [255, 255, 255]
    frame_b = frame_a.copy()
    frame_b[8:20, 10:22] = [40, 40, 40]
    captured = []

    monitor.set_floor_display_roi(8, 10, 16, 16)
    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (False, 120.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.02, "is_running": False, "confidence": 0.7}),
    )
    monkeypatch.setattr(monitor, "_detect_people", lambda _frame: False)

    def fake_process_frame(*, is_door_open, is_moving, has_people, delta_seconds):
        captured.append(is_moving)
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)
    monotonic_values = iter([100.0, 100.5])
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: next(monotonic_values))

    monitor._process_frame(frame_a)
    monitor._process_frame(frame_b)

    # A single digit transition/flash is diagnostic, not confirmed travel.
    assert captured[-1] is False
    assert monitor.get_latest_stats()["floor_display"]["changed_recently"] is True


def test_monitor_process_loop_keeps_running_after_processing_exception(monkeypatch):
    class FakeLoopCapture:
        def isOpened(self):
            return True

        def read(self):
            return True, np.zeros((16, 16, 3), dtype=np.uint8)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/demo"))
    monitor._capture = FakeLoopCapture()
    monitor._is_running = True
    calls = {"count": 0}

    monkeypatch.setattr(monitor, "_ensure_freshness", lambda: None)
    monkeypatch.setattr(monitor, "_handle_frame_success", lambda _frame: None)
    monkeypatch.setattr(monitor, "_get_target_fps", lambda _state, _motion: 1)
    monkeypatch.setattr(monitor, "_should_process", lambda _now, _fps: True)
    monkeypatch.setattr(monitor.state_machine, "get_status", lambda: {"state": "IDLE"})
    monkeypatch.setattr("backend.core.elevator_monitor.time.sleep", lambda _seconds: None)

    def fake_process_frame(_frame):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("boom")
        monitor._is_running = False

    monkeypatch.setattr(monitor, "_process_frame", fake_process_frame)

    monitor._process_loop()

    assert calls["count"] == 2
    assert monitor._last_error == "frame_process_failed: boom"


def test_monitor_process_loop_recovers_after_capture_read_exception(monkeypatch):
    class FlakyLoopCapture:
        def __init__(self):
            self.calls = 0

        def isOpened(self):
            return True

        def read(self):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("temporary decoder failure")
            return True, np.zeros((16, 16, 3), dtype=np.uint8)

    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/flaky-read"))
    monitor._capture = FlakyLoopCapture()
    monitor._is_running = True
    processed = {"count": 0}

    monkeypatch.setattr(monitor, "_ensure_freshness", lambda: None)
    monkeypatch.setattr(monitor, "_handle_frame_success", lambda _frame: None)
    monkeypatch.setattr(monitor, "_get_target_fps", lambda _state, _motion: 1)
    monkeypatch.setattr(monitor, "_should_process", lambda _now, _fps: True)
    monkeypatch.setattr(monitor.state_machine, "get_status", lambda: {"state": "IDLE"})
    monkeypatch.setattr("backend.core.elevator_monitor.time.sleep", lambda _seconds: None)

    def fake_process_frame(_frame):
        processed["count"] += 1
        monitor._is_running = False

    monkeypatch.setattr(monitor, "_process_frame", fake_process_frame)

    monitor._process_loop()

    assert processed["count"] == 1
    assert monitor._read_failures == 1


def test_monitor_releases_fallback_capture_when_later_open_attempt_raises(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig(rtsp_url="rtsp://127.0.0.1:8554/fallback-fails"))
    fallback_capture = FakeWarmupCapture([(False, None)])
    calls = {"count": 0}

    monkeypatch.setattr(
        monitor,
        "_build_capture_attempts",
        lambda _url: [(None, "rtsp_transport;tcp"), (None, "rtsp_transport;udp")],
    )
    monkeypatch.setattr(monitor, "_prime_initial_frame", lambda _capture, _url: None)

    def fake_create_capture(_url, *, backend=None, ffmpeg_options=""):
        calls["count"] += 1
        if calls["count"] == 1:
            return fallback_capture
        raise RuntimeError("decoder init failed")

    monkeypatch.setattr(monitor, "_create_capture", fake_create_capture)

    assert monitor.connect() is False
    assert fallback_capture.released is True
    assert monitor._capture is None
    assert monitor.is_connected() is False


def test_state_machine_suppresses_door_block_while_passenger_flow_continues():
    machine = StateMachine(
        "door-flow-elevator",
        StateConfig(
            door_block_time=3,
            door_block_quiet_time=2,
            consecutive_frames=1,
        ),
    )
    alarms = []
    machine.register_callback("on_door_block", lambda _context, **kwargs: alarms.append(kwargs))

    for _ in range(6):
        machine.update_door_status(True, delta_seconds=1.0, door_block_suppressed=True)

    assert alarms == []
    assert machine.context.door_timer >= 3.0
    assert machine.context.door_block_quiet_timer == 0.0


def test_state_machine_emits_door_block_after_quiet_confirmation():
    machine = StateMachine(
        "quiet-door-elevator",
        StateConfig(
            door_block_time=3,
            door_block_quiet_time=2,
            consecutive_frames=1,
        ),
    )
    alarms = []
    machine.register_callback("on_door_block", lambda _context, **kwargs: alarms.append(kwargs))

    machine.update_door_status(True, delta_seconds=1.0, door_block_suppressed=True)
    machine.update_door_status(True, delta_seconds=1.0, door_block_suppressed=True)
    machine.update_door_status(True, delta_seconds=1.0, door_block_suppressed=True)
    machine.update_door_status(True, delta_seconds=1.0, door_block_suppressed=False)
    assert alarms == []

    machine.update_door_status(True, delta_seconds=1.0, door_block_suppressed=False)

    assert len(alarms) == 1
    assert alarms[0]["door_timer"] >= 5.0
    assert alarms[0]["quiet_timer"] >= 2.0


def test_monitor_does_not_use_uncertain_occupancy_to_suppress_door_block(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig())
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    captured = {}

    monkeypatch.setattr(monitor.door_detector, "detect", lambda _frame: (True, 700.0))
    monkeypatch.setattr(monitor.motion_detector, "set_mask", lambda _mask: None)
    monkeypatch.setattr(
        monitor.motion_detector,
        "detect",
        lambda _frame: (False, {"flow_mag": 0.8, "is_running": False, "confidence": 0.9}),
    )
    monkeypatch.setattr(
        monitor,
        "_score_people",
        lambda _frame, delta_seconds=1.0: {
            "state": "uncertain",
            "detected": False,
            "confidence": 0.55,
            "features": {},
        },
    )

    def fake_process_frame(**kwargs):
        captured.update(kwargs)
        return monitor.state_machine.context

    monkeypatch.setattr(monitor.state_machine, "process_frame", fake_process_frame)
    monkeypatch.setattr("backend.core.elevator_monitor.time.monotonic", lambda: 100.0)

    monitor._process_frame(frame)

    assert captured["is_door_open"] is True
    assert captured["door_block_suppressed"] is False
    assert captured["door_block_confirmed"] is False
    assert monitor.get_latest_stats()["door"]["block_suppressed"] is False


def test_monitor_ignores_cabin_occupancy_when_deciding_door_block_suppression():
    monitor = ElevatorMonitor(ElevatorConfig(door_block_quiet_time=3))
    passenger_flow = {
        "state": "uncertain",
        "detected": False,
        "confidence": 0.56,
        "features": {},
    }
    empty_cabin = {
        "state": "none",
        "detected": False,
        "confidence": 0.0,
        "features": {},
    }
    still_motion = {"flow_mag": 0.0, "confidence": 0.0}

    assert monitor._should_suppress_door_block(
        is_door_open=True,
        occupancy_score=passenger_flow,
        motion_stats=still_motion,
        delta_seconds=1.0,
    ) is False
    assert monitor._last_door_block_suppression_reason == ""

    assert monitor._should_suppress_door_block(
        is_door_open=True,
        occupancy_score=empty_cabin,
        motion_stats=still_motion,
        delta_seconds=1.0,
    ) is False
    assert monitor._last_door_block_suppression_reason == ""

    for _ in range(8):
        suppressed = monitor._should_suppress_door_block(
            is_door_open=True,
            occupancy_score=empty_cabin,
            motion_stats=still_motion,
            delta_seconds=1.0,
        )

    assert suppressed is False
    assert monitor._last_door_block_suppression_reason == ""


def test_motion_calibration_keeps_threshold_above_reflection_noise(monkeypatch):
    detector = MotionDetector()
    frames = [np.zeros((8, 8, 3), dtype=np.uint8) for _ in range(12)]

    monkeypatch.setattr(detector, "detect_optical_flow", lambda _prev, _curr: (0.42, 0.0))
    monkeypatch.setattr(detector, "detect_frame_diff", lambda _background, _curr: 0.18)

    detector.calibrate(frames)

    assert detector.config.flow_threshold > 0.42
    assert detector.config.diff_threshold_ratio > 0.18
