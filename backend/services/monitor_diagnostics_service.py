"""Operator-facing monitor diagnostics orchestration."""

from __future__ import annotations


class MonitorDiagnosticsService:
    """Builds monitor diagnostics through a narrow service boundary."""

    def __init__(self, owner):
        self.owner = owner

    def get_monitor_diagnostics(self, elevator_id: str) -> dict:
        return self.owner._get_monitor_diagnostics_impl(elevator_id)
