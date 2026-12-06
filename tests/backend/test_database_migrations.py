import sqlite3
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.models.elevator import Elevator  # noqa: E402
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
