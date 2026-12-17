import json
import sqlite3
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.models.alarm import Alarm  # noqa: E402
from backend.models.assignee import Assignee  # noqa: E402
from backend.models.elevator import Elevator  # noqa: E402
from backend.models.elevator_lifecycle import ElevatorLifecycleEvent  # noqa: E402
from backend.models.work_order import WorkOrder  # noqa: E402
from backend.services.database import DatabaseService  # noqa: E402


def test_database_init_adds_assignee_id_to_legacy_elevators_table(tmp_path):
    db_path = tmp_path / "legacy-elevator.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE elevators (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                location TEXT DEFAULT '',
                building TEXT DEFAULT '',
                floor TEXT DEFAULT '',
                model TEXT DEFAULT 'passenger',
                camera_ip TEXT DEFAULT '',
                camera_port INTEGER DEFAULT 554,
                rtsp_url TEXT DEFAULT '',
                has_audio INTEGER DEFAULT 1,
                state TEXT DEFAULT 'offline',
                config TEXT DEFAULT '{}',
                rois TEXT DEFAULT '[]',
                is_active INTEGER DEFAULT 1,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )

    db = DatabaseService(str(db_path))

    with sqlite3.connect(db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(elevators)").fetchall()}
    assert "assignee_id" in columns

    elevator = Elevator(
        id="legacy-elevator-1",
        name="Legacy Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/legacy",
        assignee_id="assignee-1",
    )
    db.save_elevator(elevator)

    fetched = db.get_elevator("legacy-elevator-1")
    assert fetched is not None
    assert fetched.assignee_id == "assignee-1"


def test_save_elevator_repairs_legacy_elevators_table_before_roi_save(tmp_path):
    db_path = tmp_path / "legacy-runtime-elevator.db"
    db = DatabaseService(str(db_path))

    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE elevators")
        conn.execute(
            """
            CREATE TABLE elevators (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                location TEXT DEFAULT '',
                building TEXT DEFAULT '',
                floor TEXT DEFAULT '',
                model TEXT DEFAULT 'passenger',
                camera_ip TEXT DEFAULT '',
                camera_port INTEGER DEFAULT 554,
                rtsp_url TEXT DEFAULT '',
                has_audio INTEGER DEFAULT 1,
                state TEXT DEFAULT 'offline',
                config TEXT DEFAULT '{}',
                rois TEXT DEFAULT '[]',
                is_active INTEGER DEFAULT 1,
                created_at TEXT,
                updated_at TEXT
            )
            """
        )

    elevator = Elevator(
        id="legacy-runtime-elevator-1",
        name="Legacy Runtime Elevator",
        rtsp_url="rtsp://127.0.0.1:8554/runtime",
        camera_vendor="hikvision",
        camera_model="DS-IPC-K34H-LT",
        assignee_id="assignee-runtime",
    )

    db.save_elevator(elevator)

    with sqlite3.connect(db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(elevators)").fetchall()}
    assert {"last_calibration", "camera_vendor", "camera_model", "assignee_id"} <= columns

    fetched = db.get_elevator("legacy-runtime-elevator-1")
    assert fetched is not None
    assert fetched.camera_vendor == "hikvision"
    assert fetched.camera_model == "DS-IPC-K34H-LT"
    assert fetched.assignee_id == "assignee-runtime"


def test_legacy_roi_with_extra_fields_in_calibration_and_rois_loads_cleanly(tmp_path):
    db_path = tmp_path / "legacy-roi.db"
    db = DatabaseService(str(db_path))

    legacy_rois = [
        {
            "id": "roi-door-1",
            "x": 10,
            "y": 20,
            "width": 100,
            "height": 200,
            "type": "door",
            "name": "门缝",
            "color": [0, 255, 0],
            "enabled": True,
        }
    ]
    legacy_calibration = {
        "mode": "auto",
        "legacy_calibration_flag": True,
        "door_baseline_reference_roi": {
            "id": "roi-door-1",
            "x": 10,
            "y": 20,
            "width": 100,
            "height": 200,
            "type": "door",
            "name": "门缝",
            "enabled": True,
        },
    }

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO elevators (id, name, rois, last_calibration, is_active)
            VALUES (?, ?, ?, ?, 1)
            """,
            (
                "legacy-roi-elevator",
                "Legacy ROI Elevator",
                json.dumps(legacy_rois, ensure_ascii=False),
                json.dumps(legacy_calibration, ensure_ascii=False),
            ),
        )

    all_elevators = db.get_all_elevators()
    assert len(all_elevators) == 1

    fetched = db.get_elevator("legacy-roi-elevator")
    assert fetched is not None
    assert len(fetched.rois) == 1
    assert (fetched.rois[0].x, fetched.rois[0].y, fetched.rois[0].width, fetched.rois[0].height) == (10, 20, 100, 200)
    assert fetched.rois[0].type == "door"
    assert fetched.rois[0].name == "门缝"

    ref_roi = fetched.last_calibration.door_baseline_reference_roi
    assert ref_roi is not None
    assert (ref_roi.x, ref_roi.y, ref_roi.width, ref_roi.height) == (10, 20, 100, 200)
    assert ref_roi.type == "door"
    assert ref_roi.name == "门缝"

    assert db.save_elevator(fetched)
    reloaded = db.get_elevator("legacy-roi-elevator")
    assert reloaded is not None
    assert reloaded.rois == fetched.rois
    assert reloaded.last_calibration.door_baseline_reference_roi == ref_roi


def test_domain_models_from_dict_ignore_unknown_legacy_fields():
    elevator = Elevator.from_dict(
        {
            "id": "el-1",
            "name": "Elevator 1",
            "legacy_unknown_field": "ignored",
        }
    )
    alarm = Alarm.from_dict(
        {
            "id": "al-1",
            "elevator_id": "el-1",
            "elevator_name": "Elevator 1",
            "alarm_type": "trap",
            "legacy_unknown_field": "ignored",
        }
    )
    assignee = Assignee.from_dict(
        {
            "id": "as-1",
            "name": "Assignee 1",
            "legacy_unknown_field": "ignored",
        }
    )
    work_order = WorkOrder.from_dict(
        {
            "id": "wo-1",
            "alarm_id": "al-1",
            "elevator_id": "el-1",
            "elevator_name": "Elevator 1",
            "work_order_type": "trap",
            "timeline_json": [{"event": "created"}],
            "legacy_unknown_field": "ignored",
        }
    )
    lifecycle = ElevatorLifecycleEvent.from_dict(
        {
            "id": "lc-1",
            "elevator_id": "el-1",
            "stage": "operation",
            "title": "Routine check",
            "legacy_unknown_field": "ignored",
        }
    )

    assert elevator.id == "el-1"
    assert alarm.id == "al-1"
    assert assignee.id == "as-1"
    assert work_order.id == "wo-1"
    assert work_order.timeline == [{"event": "created"}]
    assert lifecycle.id == "lc-1"
