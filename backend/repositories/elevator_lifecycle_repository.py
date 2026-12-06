"""Elevator lifecycle persistence boundary."""

from __future__ import annotations


class ElevatorLifecycleRepository:
    def __init__(self, db):
        self.db = db

    def save(self, event) -> bool:
        return self.db.save_elevator_lifecycle_event(event)

    def get(self, event_id: str, *, include_deleted: bool = False):
        return self.db.get_elevator_lifecycle_event(
            event_id,
            include_deleted=include_deleted,
        )

    def list(self, *, elevator_id: str = "", include_deleted: bool = False):
        return self.db.get_elevator_lifecycle_events(
            elevator_id=elevator_id,
            include_deleted=include_deleted,
        )

    def soft_delete(self, event_id: str) -> bool:
        return self.db.delete_elevator_lifecycle_event(event_id)
