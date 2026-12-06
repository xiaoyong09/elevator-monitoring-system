"""Alarm persistence boundary."""

from __future__ import annotations


class AlarmRepository:
    def __init__(self, db):
        self.db = db

    def save(self, alarm) -> bool:
        return self.db.save_alarm(alarm)

    def get(self, alarm_id: str):
        return self.db.get_alarm(alarm_id)

    def list(self, **filters):
        return self.db.get_alarms(**filters)

    def pending(self):
        return self.db.get_pending_alarms()

    def update_status(self, alarm_id: str, status, handler: str = "", note: str = "") -> bool:
        return self.db.update_alarm_status(alarm_id, status, handler=handler, note=note)

    def stats(self, days: int = 30):
        return self.db.get_alarm_stats(days=days)

    def trend(self, days: int = 7, **filters):
        return self.db.get_alarm_trend(days=days, **filters)
