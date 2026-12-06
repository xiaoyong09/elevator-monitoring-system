"""Local voice runtime boundary."""

from __future__ import annotations


class VoiceRuntimeService:
    """Owns local TTS lifecycle and runtime status."""

    def __init__(self, owner):
        self.owner = owner

    def start(self) -> bool:
        return self.owner._start_runtime_impl()

    def stop(self):
        return self.owner._stop_runtime_impl()

    def is_runtime_available(self) -> bool:
        return self.owner._is_runtime_available_impl()

    def get_runtime_status(self) -> dict:
        return self.owner._get_runtime_status_impl()
