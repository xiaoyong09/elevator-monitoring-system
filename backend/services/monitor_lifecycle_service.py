"""Monitor lifecycle orchestration for elevator runtime monitors."""

from __future__ import annotations


class MonitorLifecycleService:
    """Owns start/stop/restart operations for elevator monitor instances."""

    def __init__(self, owner):
        self.owner = owner

    def start_monitor(self, elevator_id: str) -> bool:
        return self.owner._start_monitor_impl(elevator_id)

    def stop_monitor(self, elevator_id: str) -> bool:
        return self.owner._stop_monitor_impl(elevator_id)

    def restart_monitor(self, elevator_id: str) -> bool:
        return self.owner._restart_monitor_impl(elevator_id)

    def get_monitor(self, elevator_id: str):
        return self.owner._monitors.get(elevator_id)

    def start_all_monitors(self):
        for elevator_id in list(self.owner._elevators.keys()):
            self.start_monitor(elevator_id)

    def stop_all_monitors(self):
        for elevator_id in list(self.owner._monitors.keys()):
            self.stop_monitor(elevator_id)
