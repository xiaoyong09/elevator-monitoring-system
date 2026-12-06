"""
数据库服务，基于 SQLite 的轻量级数据存储。
"""

from contextlib import contextmanager
from datetime import datetime, timedelta
import json
import os
import sqlite3
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from ..models.assignee import Assignee
from ..models.alarm import Alarm, AlarmStatus, AlarmType
from ..models.elevator import Elevator, ElevatorStateEnum
from ..models.elevator_lifecycle import ElevatorLifecycleEvent
from ..models.work_order import WorkOrder


ELEVATOR_COLUMN_MIGRATIONS = {
    "last_calibration": "TEXT DEFAULT NULL",
    "camera_vendor": "TEXT DEFAULT ''",
    "camera_model": "TEXT DEFAULT ''",
    "assignee_id": "TEXT DEFAULT ''",
}


class DatabaseService:
    """数据库服务"""

    def __init__(self, db_path: str = "./data/elevator.db"):
        self.db_path = db_path
        self._busy_timeout_ms = 15000
        self._write_lock = threading.Lock()
        self._diagnostic_lock = threading.Lock()
        self._diagnostics = dict(connection_failures=0, busy_errors=0, max_transaction_ms=0.0, max_write_wait_ms=0.0)
        self._ensure_dir()
        self._init_db()
        from .project_access import ProjectAccessStore
        self.project_access = ProjectAccessStore(self)
        self.project_access.init_schema()

    def _ensure_dir(self):
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=self._busy_timeout_ms / 1000.0)

    def _apply_connection_pragmas(self, conn, *, write: bool = False):
        cursor = conn.cursor()
        # WAL 模式已持久化到数据库文件头，无需每次连接重复设置
        cursor.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        cursor.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def _get_connection(self, *, write: bool = False):
        started = time.monotonic()
        if write:
            self._write_lock.acquire()
        wait_ms = (time.monotonic() - started) * 1000
        conn = None
        try:
            conn = self._connect()
            conn.row_factory = sqlite3.Row
            self._apply_connection_pragmas(conn, write=write)
            yield conn
            conn.commit()
        except Exception as exc:
            with self._diagnostic_lock:
                self._diagnostics['connection_failures'] += int(conn is None)
                self._diagnostics['busy_errors'] += int(isinstance(exc, sqlite3.OperationalError) and ('locked' in str(exc).lower() or 'busy' in str(exc).lower()))
            if conn is not None:
                conn.rollback()
            raise
        finally:
            try:
                if conn is not None:
                    conn.close()
            finally:
                if write:
                    self._write_lock.release()
            with self._diagnostic_lock:
                self._diagnostics['max_transaction_ms'] = round(max(self._diagnostics['max_transaction_ms'], (time.monotonic()-started)*1000), 2)
                self._diagnostics['max_write_wait_ms'] = round(max(self._diagnostics['max_write_wait_ms'], wait_ms), 2)

    def diagnostics(self):
        with self._diagnostic_lock:
            return {**self._diagnostics, 'write_lock_held': self._write_lock.locked()}

    def _init_db(self):
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            # WAL 模式持久化到数据库文件头，初始化时设置一次即可
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS elevators (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT DEFAULT '',
                    building TEXT DEFAULT '',
                    floor TEXT DEFAULT '',
                    model TEXT DEFAULT 'passenger',
                    camera_ip TEXT DEFAULT '',
                    camera_port INTEGER DEFAULT 554,
                    camera_vendor TEXT DEFAULT '',
                    camera_model TEXT DEFAULT '',
                    rtsp_url TEXT DEFAULT '',
                    has_audio INTEGER DEFAULT 1,
                    assignee_id TEXT DEFAULT '',
                    state TEXT DEFAULT 'offline',
                    config TEXT DEFAULT '{}',
                    rois TEXT DEFAULT '[]',
                    is_active INTEGER DEFAULT 1,
                    created_at TEXT,
                    updated_at TEXT
                )
                """
            )
            self._ensure_elevator_columns(cursor)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS assignees (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    phone TEXT DEFAULT '',
                    wechat_openid TEXT DEFAULT '',
                    is_active INTEGER DEFAULT 1,
                    notes TEXT DEFAULT '',
                    created_at TEXT,
                    updated_at TEXT
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS alarms (
                    id TEXT PRIMARY KEY,
                    elevator_id TEXT NOT NULL,
                    elevator_name TEXT,
                    alarm_type TEXT NOT NULL,
                    level TEXT DEFAULT 'warning',
                    status TEXT DEFAULT 'pending',
                    description TEXT DEFAULT '',
                    location TEXT DEFAULT '',
                    handler TEXT DEFAULT '',
                    handler_phone TEXT DEFAULT '',
                    handle_note TEXT DEFAULT '',
                    extra_data TEXT DEFAULT '{}',
                    images TEXT DEFAULT '[]',
                    audio_url TEXT DEFAULT '',
                    occurred_at TEXT,
                    resolved_at TEXT,
                    duration_seconds INTEGER DEFAULT 0,
                    created_at TEXT,
                    updated_at TEXT,
                    FOREIGN KEY (elevator_id) REFERENCES elevators(id)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS work_orders (
                    id TEXT PRIMARY KEY,
                    alarm_id TEXT NOT NULL,
                    elevator_id TEXT NOT NULL,
                    elevator_name TEXT DEFAULT '',
                    work_order_type TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    assignee_id TEXT DEFAULT '',
                    assignee_name TEXT DEFAULT '',
                    wechat_openid TEXT DEFAULT '',
                    message_status TEXT DEFAULT 'pending',
                    message_error TEXT DEFAULT '',
                    message_id TEXT DEFAULT '',
                    snapshot_path TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    timeline_json TEXT DEFAULT '[]',
                    created_at TEXT,
                    updated_at TEXT,
                    resolved_at TEXT,
                    last_reminded_at TEXT,
                    reminder_count INTEGER DEFAULT 0
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS elevator_lifecycle_events (
                    id TEXT PRIMARY KEY,
                    elevator_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    occurred_at TEXT DEFAULT NULL,
                    due_at TEXT DEFAULT NULL,
                    completed_at TEXT DEFAULT NULL,
                    responsible_party TEXT DEFAULT '',
                    vendor TEXT DEFAULT '',
                    certificate_no TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    attachments_json TEXT DEFAULT '[]',
                    is_deleted INTEGER DEFAULT 0,
                    created_at TEXT,
                    updated_at TEXT,
                    FOREIGN KEY (elevator_id) REFERENCES elevators(id)
                )
                """
            )
            work_order_columns = {row["name"] for row in cursor.execute("PRAGMA table_info(work_orders)").fetchall()}
            if "timeline_json" not in work_order_columns:
                cursor.execute("ALTER TABLE work_orders ADD COLUMN timeline_json TEXT DEFAULT '[]'")
            if "last_reminded_at" not in work_order_columns:
                cursor.execute("ALTER TABLE work_orders ADD COLUMN last_reminded_at TEXT DEFAULT NULL")
            if "reminder_count" not in work_order_columns:
                cursor.execute("ALTER TABLE work_orders ADD COLUMN reminder_count INTEGER DEFAULT 0")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_elevator ON alarms(elevator_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_status ON alarms(status)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_alarms_occurred ON alarms(occurred_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_elevator ON elevator_lifecycle_events(elevator_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_stage ON elevator_lifecycle_events(stage)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_due ON elevator_lifecycle_events(due_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_lifecycle_deleted ON elevator_lifecycle_events(is_deleted)")

    def _ensure_elevator_columns(self, cursor) -> None:
        elevator_columns = {row["name"] for row in cursor.execute("PRAGMA table_info(elevators)").fetchall()}
        for column, definition in ELEVATOR_COLUMN_MIGRATIONS.items():
            if column not in elevator_columns:
                cursor.execute(f"ALTER TABLE elevators ADD COLUMN {column} {definition}")

    def save_elevator(self, elevator: Elevator) -> bool:
        elevator.normalize_directory_fields()
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            self._ensure_elevator_columns(cursor)
            cursor.execute(
                """
                INSERT OR REPLACE INTO elevators
                (id, name, location, building, floor, model, camera_ip, camera_port,
                 camera_vendor, camera_model, rtsp_url, has_audio, assignee_id, state,
                 config, last_calibration, rois, is_active, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    elevator.id,
                    elevator.name,
                    elevator.location,
                    elevator.building,
                    elevator.floor,
                    elevator.model.value,
                    elevator.camera_ip,
                    elevator.camera_port,
                    elevator.camera_vendor,
                    elevator.camera_model,
                    elevator.rtsp_url,
                    1 if elevator.has_audio else 0,
                    elevator.assignee_id,
                    elevator.state.value,
                    json.dumps(elevator.config.to_dict(), ensure_ascii=False),
                    json.dumps(
                        elevator.last_calibration.to_dict(), ensure_ascii=False
                    ) if elevator.last_calibration else None,
                    json.dumps(
                        [item.__dict__ if hasattr(item, "__dict__") else item for item in elevator.rois],
                        ensure_ascii=False,
                    ),
                    1 if elevator.is_active else 0,
                    elevator.created_at.isoformat() if elevator.created_at else datetime.now().isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            cursor.execute('INSERT OR IGNORE INTO access_elevator_projects VALUES (?,?)', (elevator.id, 'default'))
            return True

    def create_assignee(
        self,
        name: str,
        phone: str = "",
        wechat_openid: str = "",
        is_active: bool = True,
        notes: str = "",
    ) -> Assignee:
        assignee = Assignee(
            id=str(uuid.uuid4()),
            name=name,
            phone=phone,
            wechat_openid=wechat_openid,
            is_active=is_active,
            notes=notes,
        )
        self.save_assignee(assignee)
        return assignee

    def save_assignee(self, assignee: Assignee) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO assignees
                (id, name, phone, wechat_openid, is_active, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    assignee.id,
                    assignee.name,
                    assignee.phone,
                    assignee.wechat_openid,
                    1 if assignee.is_active else 0,
                    assignee.notes,
                    assignee.created_at.isoformat() if assignee.created_at else datetime.now().isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_assignees(self, active_only: bool = False) -> List[Assignee]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if active_only:
                cursor.execute("SELECT * FROM assignees WHERE is_active = 1 ORDER BY name")
            else:
                cursor.execute("SELECT * FROM assignees ORDER BY name")
            return [self._row_to_assignee(row) for row in cursor.fetchall()]

    def get_assignee(self, assignee_id: str) -> Optional[Assignee]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM assignees WHERE id = ?", (assignee_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_assignee(row)
        return None

    def get_elevator(self, elevator_id: str) -> Optional[Elevator]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM elevators WHERE id = ?", (elevator_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_elevator(row)
        return None

    def get_all_elevators(self, active_only: bool = True) -> List[Elevator]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if active_only:
                cursor.execute("SELECT * FROM elevators WHERE is_active = 1 ORDER BY name")
            else:
                cursor.execute("SELECT * FROM elevators ORDER BY name")
            return [self._row_to_elevator(row) for row in cursor.fetchall()]

    def update_elevator_state(self, elevator_id: str, state: ElevatorStateEnum) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "UPDATE elevators SET state = ?, updated_at = ? WHERE id = ?",
                (state.value, datetime.now().isoformat(), elevator_id),
            )
            return cursor.rowcount > 0

    def delete_elevator(self, elevator_id: str) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE elevators SET is_active = 0 WHERE id = ?", (elevator_id,))
            return cursor.rowcount > 0

    def save_elevator_lifecycle_event(self, event: ElevatorLifecycleEvent) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO elevator_lifecycle_events
                (id, elevator_id, stage, title, status, occurred_at, due_at, completed_at,
                 responsible_party, vendor, certificate_no, notes, attachments_json,
                 is_deleted, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.elevator_id,
                    event.stage.value,
                    event.title,
                    event.status.value,
                    event.occurred_at.isoformat() if event.occurred_at else None,
                    event.due_at.isoformat() if event.due_at else None,
                    event.completed_at.isoformat() if event.completed_at else None,
                    event.responsible_party,
                    event.vendor,
                    event.certificate_no,
                    event.notes,
                    json.dumps(event.attachments or [], ensure_ascii=False),
                    1 if event.is_deleted else 0,
                    event.created_at.isoformat() if event.created_at else datetime.now().isoformat(),
                    datetime.now().isoformat(),
                ),
            )
            return True

    def get_elevator_lifecycle_event(
        self,
        event_id: str,
        *,
        include_deleted: bool = False,
    ) -> Optional[ElevatorLifecycleEvent]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM elevator_lifecycle_events WHERE id = ?"
            params = [event_id]
            if not include_deleted:
                sql += " AND is_deleted = 0"
            cursor.execute(sql, params)
            row = cursor.fetchone()
            if row:
                return self._row_to_elevator_lifecycle_event(row)
        return None

    def get_elevator_lifecycle_events(
        self,
        *,
        elevator_id: str = "",
        include_deleted: bool = False,
    ) -> List[ElevatorLifecycleEvent]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM elevator_lifecycle_events WHERE 1=1"
            params = []
            if elevator_id:
                sql += " AND elevator_id = ?"
                params.append(elevator_id)
            if not include_deleted:
                sql += " AND is_deleted = 0"
            sql += " ORDER BY COALESCE(occurred_at, due_at, created_at) DESC, created_at DESC"
            cursor.execute(sql, params)
            return [self._row_to_elevator_lifecycle_event(row) for row in cursor.fetchall()]

    def delete_elevator_lifecycle_event(self, event_id: str) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE elevator_lifecycle_events
                SET is_deleted = 1, updated_at = ?
                WHERE id = ? AND is_deleted = 0
                """,
                (datetime.now().isoformat(), event_id),
            )
            return cursor.rowcount > 0

    def _row_to_elevator(self, row: sqlite3.Row) -> Elevator:
        data = dict(row)
        data["model"] = data.get("model", "passenger")
        data["state"] = data.get("state", "offline")
        data["has_audio"] = bool(data.get("has_audio", 1))
        data["is_active"] = bool(data.get("is_active", 1))
        if data.get("config") and isinstance(data["config"], str):
            data["config"] = json.loads(data["config"])
        if data.get("last_calibration") and isinstance(data["last_calibration"], str):
            data["last_calibration"] = json.loads(data["last_calibration"])
        if data.get("rois") and isinstance(data["rois"], str):
            data["rois"] = json.loads(data["rois"])
        else:
            data["rois"] = []
        return Elevator.from_dict(data)

    def _row_to_elevator_lifecycle_event(self, row: sqlite3.Row) -> ElevatorLifecycleEvent:
        data = dict(row)
        if data.get("attachments_json") and isinstance(data["attachments_json"], str):
            data["attachments"] = json.loads(data["attachments_json"])
        else:
            data["attachments"] = []
        data.pop("attachments_json", None)
        data["is_deleted"] = bool(data.get("is_deleted", 0))
        return ElevatorLifecycleEvent.from_dict(data)

    def _row_to_assignee(self, row: sqlite3.Row) -> Assignee:
        return Assignee.from_dict(dict(row))

    def save_alarm(self, alarm: Alarm) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO alarms
                (id, elevator_id, elevator_name, alarm_type, level, status, description,
                 location, handler, handler_phone, handle_note, extra_data, images,
                 audio_url, occurred_at, resolved_at, duration_seconds, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alarm.id,
                    alarm.elevator_id,
                    alarm.elevator_name,
                    alarm.alarm_type.value,
                    alarm.level.value,
                    alarm.status.value,
                    alarm.description,
                    alarm.location,
                    alarm.handler,
                    alarm.handler_phone,
                    alarm.handle_note,
                    json.dumps(alarm.extra_data, ensure_ascii=False),
                    json.dumps(alarm.images, ensure_ascii=False),
                    alarm.audio_url,
                    alarm.occurred_at.isoformat() if alarm.occurred_at else None,
                    alarm.resolved_at.isoformat() if alarm.resolved_at else None,
                    alarm.duration_seconds,
                    alarm.created_at.isoformat() if alarm.created_at else None,
                    datetime.now().isoformat(),
                ),
            )
            self.project_access.register_alarm(conn, alarm)
            return True

    def get_alarm(self, alarm_id: str) -> Optional[Alarm]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM alarms WHERE id = ?", (alarm_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_alarm(row)
        return None

    def save_work_order(self, work_order: WorkOrder) -> bool:
        with self._get_connection(write=True) as conn:
            self.project_access.reconcile_work_order(conn, work_order)
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT OR REPLACE INTO work_orders
                (id, alarm_id, elevator_id, elevator_name, work_order_type, status,
                 assignee_id, assignee_name, wechat_openid, message_status, message_error,
                 message_id, snapshot_path, notes, timeline_json, created_at, updated_at, resolved_at,
                 last_reminded_at, reminder_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    work_order.id,
                    work_order.alarm_id,
                    work_order.elevator_id,
                    work_order.elevator_name,
                    work_order.work_order_type,
                    work_order.status.value,
                    work_order.assignee_id,
                    work_order.assignee_name,
                    work_order.wechat_openid,
                    work_order.message_status.value,
                    work_order.message_error,
                    work_order.message_id,
                    work_order.snapshot_path,
                    work_order.notes,
                    json.dumps(work_order.timeline or [], ensure_ascii=False),
                    work_order.created_at.isoformat() if work_order.created_at else None,
                    work_order.updated_at.isoformat() if work_order.updated_at else None,
                    work_order.resolved_at.isoformat() if work_order.resolved_at else None,
                    work_order.last_reminded_at.isoformat() if work_order.last_reminded_at else None,
                    int(work_order.reminder_count or 0),
                ),
            )
            return True

    def get_work_orders(
        self,
        limit: int = 100,
        alarm_id: Optional[str] = None,
        elevator_id: Optional[str] = None,
        assignee_id: Optional[str] = None,
        status: Optional[str] = None,
        date_field: str = "activity",
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[WorkOrder]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM work_orders WHERE 1=1"
            params = []
            if alarm_id:
                sql += " AND alarm_id = ?"
                params.append(alarm_id)
            if elevator_id:
                sql += " AND elevator_id = ?"
                params.append(elevator_id)
            if assignee_id:
                sql += " AND assignee_id = ?"
                params.append(assignee_id)
            if status:
                if status == "open":
                    sql += " AND status NOT IN (?, ?)"
                    params.extend(["resolved", "closed"])
                else:
                    sql += " AND status = ?"
                    params.append(status)

            if start_date or end_date:
                if date_field == "activity":
                    activity_clauses = []
                    for field_name in ("created_at", "last_reminded_at", "resolved_at"):
                        field_sql = f"({field_name} IS NOT NULL"
                        field_params = []
                        if start_date:
                            field_sql += f" AND {field_name} >= ?"
                            field_params.append(start_date.isoformat())
                        if end_date:
                            field_sql += f" AND {field_name} <= ?"
                            field_params.append(end_date.isoformat())
                        field_sql += ")"
                        activity_clauses.append((field_sql, field_params))
                    sql += " AND (" + " OR ".join(item[0] for item in activity_clauses) + ")"
                    for _, field_params in activity_clauses:
                        params.extend(field_params)
                else:
                    if start_date:
                        sql += f" AND {date_field} >= ?"
                        params.append(start_date.isoformat())
                    if end_date:
                        sql += f" AND {date_field} <= ?"
                        params.append(end_date.isoformat())
            sql += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            cursor.execute(sql, params)
            return [self._row_to_work_order(row) for row in cursor.fetchall()]

    def get_work_order(self, work_order_id: str) -> Optional[WorkOrder]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM work_orders WHERE id = ?", (work_order_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_work_order(row)
        return None

    def get_alarms(
        self,
        elevator_id: Optional[str] = None,
        status: Optional[AlarmStatus] = None,
        alarm_type: Optional[AlarmType] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Alarm]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = "SELECT * FROM alarms WHERE 1=1"
            params = []

            if elevator_id:
                sql += " AND elevator_id = ?"
                params.append(elevator_id)
            if status:
                sql += " AND status = ?"
                params.append(status.value)
            if alarm_type:
                sql += " AND alarm_type = ?"
                params.append(alarm_type.value)
            if start_date:
                sql += " AND occurred_at >= ?"
                params.append(start_date.isoformat())
            if end_date:
                sql += " AND occurred_at <= ?"
                params.append(end_date.isoformat())

            sql += " ORDER BY occurred_at DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])
            cursor.execute(sql, params)
            return [self._row_to_alarm(row) for row in cursor.fetchall()]

    def get_pending_alarms(self) -> List[Alarm]:
        return self.get_alarms(status=AlarmStatus.PENDING)

    def update_alarm_status(
        self,
        alarm_id: str,
        status: AlarmStatus,
        handler: str = "",
        note: str = "",
    ) -> bool:
        with self._get_connection(write=True) as conn:
            cursor = conn.cursor()
            now = datetime.now().isoformat()
            if status == AlarmStatus.RESOLVED:
                cursor.execute(
                    """
                    UPDATE alarms
                    SET status = ?, resolved_at = ?, handler = ?, handle_note = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (status.value, now, handler, note, now, alarm_id),
                )
            else:
                cursor.execute(
                    """
                    UPDATE alarms
                    SET status = ?, handler = ?, handle_note = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (status.value, handler, note, now, alarm_id),
                )
            return cursor.rowcount > 0

    def get_alarm_stats(self, days: int = 30) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            start_date = datetime.now().replace(day=1).isoformat()
            cursor.execute(
                "SELECT COUNT(*) FROM alarms WHERE occurred_at >= ?",
                (start_date,),
            )
            total = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM alarms WHERE status = 'pending'")
            pending = cursor.fetchone()[0]

            cursor.execute(
                """
                SELECT alarm_type, COUNT(*) as count
                FROM alarms
                WHERE occurred_at >= ?
                GROUP BY alarm_type
                """,
                (start_date,),
            )
            by_type = {row[0]: row[1] for row in cursor.fetchall()}

            cursor.execute("SELECT status, COUNT(*) as count FROM alarms GROUP BY status")
            by_status = {row[0]: row[1] for row in cursor.fetchall()}

            return {
                "total": total,
                "pending": pending,
                "by_type": by_type,
                "by_status": by_status,
                "period_days": days,
            }

    def get_alarm_trend(
        self,
        days: int = 7,
        *,
        elevator_id: Optional[str] = None,
        status: Optional[str] = None,
        alarm_type: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        safe_days = max(1, min(int(days or 7), 90))
        if start_date and end_date and start_date > end_date:
            start_date, end_date = end_date, start_date

        if start_date or end_date:
            start_day = (start_date or end_date).date()
            end_day_inclusive = (end_date or start_date).date()
            if start_day > end_day_inclusive:
                start_day, end_day_inclusive = end_day_inclusive, start_day
            trend_days = (end_day_inclusive - start_day).days + 1
            end_day = end_day_inclusive + timedelta(days=1)
        else:
            today = datetime.now().date()
            start_day = today - timedelta(days=safe_days - 1)
            end_day_inclusive = today
            trend_days = safe_days
            end_day = today + timedelta(days=1)

        status_keys = [item.value for item in AlarmStatus]
        type_keys = [item.value for item in AlarmType]
        series_map = {}
        for offset in range(trend_days):
            day = start_day + timedelta(days=offset)
            day_key = day.isoformat()
            series_map[day_key] = {
                "date": day_key,
                "label": day.strftime("%m-%d"),
                "total": 0,
                **{key: 0 for key in status_keys},
                "by_type": {key: 0 for key in type_keys},
            }

        with self._get_connection() as conn:
            cursor = conn.cursor()
            sql = """
                SELECT occurred_at, alarm_type, status, elevator_id, elevator_name
                FROM alarms
                WHERE occurred_at >= ? AND occurred_at < ?
            """
            params = [
                datetime.combine(start_day, datetime.min.time()).isoformat(),
                datetime.combine(end_day, datetime.min.time()).isoformat(),
            ]

            if elevator_id:
                sql += " AND elevator_id = ?"
                params.append(elevator_id)
            if status:
                sql += " AND status = ?"
                params.append(status)
            if alarm_type:
                sql += " AND alarm_type = ?"
                params.append(alarm_type)

            sql += " ORDER BY occurred_at ASC"
            cursor.execute(sql, params)
            rows = cursor.fetchall()

        by_type = {key: 0 for key in type_keys}
        by_status = {key: 0 for key in status_keys}
        elevator_totals: Dict[str, Dict[str, Any]] = {}

        for row in rows:
            occurred_at = row["occurred_at"]
            if not occurred_at:
                continue

            try:
                occurred_day = datetime.fromisoformat(occurred_at).date().isoformat()
            except ValueError:
                continue

            bucket = series_map.get(occurred_day)
            if not bucket:
                continue

            row_status = str(row["status"] or "")
            row_type = str(row["alarm_type"] or "")
            row_elevator_id = str(row["elevator_id"] or "")
            row_elevator_name = str(row["elevator_name"] or row_elevator_id or "-")

            bucket["total"] += 1
            if row_status in by_status:
                bucket[row_status] += 1
                by_status[row_status] += 1
            else:
                by_status[row_status] = by_status.get(row_status, 0) + 1
            if row_type in by_type:
                bucket["by_type"][row_type] += 1
                by_type[row_type] += 1
            else:
                bucket["by_type"][row_type] = bucket["by_type"].get(row_type, 0) + 1
                by_type[row_type] = by_type.get(row_type, 0) + 1

            elevator_entry = elevator_totals.setdefault(
                row_elevator_id,
                {
                    "elevator_id": row_elevator_id,
                    "elevator_name": row_elevator_name,
                    "total": 0,
                },
            )
            elevator_entry["total"] += 1

        series = list(series_map.values())
        peak_day = max(series, key=lambda item: (item["total"], item["date"])) if series else None
        total = sum(item["total"] for item in series)
        top_elevators = sorted(
            elevator_totals.values(),
            key=lambda item: (-item["total"], item["elevator_name"], item["elevator_id"]),
        )[:5]

        return {
            "summary": {
                "total": total,
                "pending": by_status.get(AlarmStatus.PENDING.value, 0),
                "resolved_or_closed": by_status.get(AlarmStatus.RESOLVED.value, 0)
                + by_status.get(AlarmStatus.CLOSED.value, 0),
                "average_daily": round(total / trend_days, 2),
                "peak_day": peak_day or {"date": "", "label": "-", "total": 0},
            },
            "series": series,
            "by_type": by_type,
            "by_status": by_status,
            "top_elevators": top_elevators,
        }

    def _row_to_alarm(self, row: sqlite3.Row) -> Alarm:
        data = dict(row)
        if data.get("extra_data") and isinstance(data["extra_data"], str):
            data["extra_data"] = json.loads(data["extra_data"])
        if data.get("images") and isinstance(data["images"], str):
            data["images"] = json.loads(data["images"])
        else:
            data["images"] = []
        return Alarm.from_dict(data)

    def _row_to_work_order(self, row: sqlite3.Row) -> WorkOrder:
        data = dict(row)
        if data.get("timeline_json") and isinstance(data["timeline_json"], str):
            data["timeline_json"] = json.loads(data["timeline_json"])
        else:
            data["timeline_json"] = []
        return WorkOrder.from_dict(data)
