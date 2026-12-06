"""Alarm snapshot and evidence capture boundary."""

from __future__ import annotations


class AlarmEvidenceService:
    """Captures and persists alarm evidence without exposing monitor internals."""

    def __init__(self, owner):
        self.owner = owner

    def attach_alarm_snapshot(self, alarm, alarm_type) -> None:
        self.owner._attach_alarm_snapshot_impl(alarm, alarm_type)
