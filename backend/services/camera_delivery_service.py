"""Camera-side voice delivery boundary."""

from __future__ import annotations


class CameraDeliveryService:
    """Delivers rendered audio through camera talkback adapters."""

    def __init__(self, owner):
        self.owner = owner

    def deliver_camera_audio(self, **kwargs) -> dict:
        return self.owner._deliver_camera_audio_impl(**kwargs)
