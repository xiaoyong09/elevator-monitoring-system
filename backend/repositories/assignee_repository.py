"""Assignee persistence boundary."""

from __future__ import annotations


class AssigneeRepository:
    def __init__(self, db):
        self.db = db

    def create(self, **fields):
        return self.db.create_assignee(**fields)

    def save(self, assignee) -> bool:
        return self.db.save_assignee(assignee)

    def get(self, assignee_id: str):
        return self.db.get_assignee(assignee_id)

    def list(self, active_only: bool = False):
        return self.db.get_assignees(active_only=active_only)
