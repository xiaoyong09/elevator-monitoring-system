"""Camera voice-delivery capability boundary."""

from __future__ import annotations


class CameraCapabilityService:
    """Describes whether a camera can receive voice delivery."""

    def __init__(self, owner):
        self.owner = owner

    def describe_delivery_capability(self, elevator=None) -> dict:
        return self.owner._describe_delivery_capability_impl(elevator=elevator)

    def build_test_preflight(self, elevator=None) -> dict:
        return self.owner._build_test_preflight_impl(elevator=elevator)
