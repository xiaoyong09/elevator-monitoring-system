"""Elevator persistence boundary."""

from __future__ import annotations


class ElevatorRepository:
    def __init__(self, db):
        self.db = db

    def save(self, elevator) -> bool:
        return self.db.save_elevator(elevator)

    def get(self, elevator_id: str):
        return self.db.get_elevator(elevator_id)

    def list(self, active_only: bool = True):
        return self.db.get_all_elevators(active_only=active_only)

    def update_state(self, elevator_id: str, state) -> bool:
        return self.db.update_elevator_state(elevator_id, state)

    def delete(self, elevator_id: str) -> bool:
        return self.db.delete_elevator(elevator_id)
