from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from typing import Any

from ..models.elevator import ElevatorConfig, RecognitionProfile


class RecognitionProfileService:
    """Produces conservative, review-backed per-elevator recommendations."""

    def recommend(self, elevator, samples: list[dict[str, Any]]) -> RecognitionProfile:
        relevant = [item for item in samples if str(item.get("elevator_id") or "") == elevator.id]
        labelled = [item for item in relevant if item.get("expected") in {True, False}]
        false_positives = [item for item in labelled if item.get("expected") is False and item.get("predicted") is True]
        by_type: dict[str, int] = {}
        for item in false_positives:
            alarm_type = str(item.get("alarm_type") or "other")
            by_type[alarm_type] = by_type.get(alarm_type, 0) + 1

        current = ElevatorConfig.from_dict(elevator.config.to_dict())
        recommended = ElevatorConfig.from_dict(current.to_dict())
        reasons: list[str] = []
        # Do not tune from a tiny set. Recommendations remain review-only.
        if len(labelled) >= 3:
            if by_type.get("trap", 0) >= 2:
                recommended.suspect_threshold = min(600, int(round(current.suspect_threshold * 1.1)))
                reasons.append("trap_false_positive_rate")
            if by_type.get("door_block", 0) >= 2:
                recommended.door_block_time = min(600, int(round(current.door_block_time * 1.1)))
                reasons.append("door_block_false_positive_rate")
            if by_type.get("door_cycle", 0) >= 2:
                recommended.door_cycle_count_threshold = min(20, current.door_cycle_count_threshold + 1)
                reasons.append("door_cycle_false_positive_rate")

        profile = getattr(elevator, "recognition_profile", None) or RecognitionProfile()
        profile.sample_count = len(labelled)
        profile.quality = {
            "labelled_samples": len(labelled),
            "false_positives": len(false_positives),
            "false_positive_rate": round(len(false_positives) / len(labelled), 4) if labelled else None,
            "by_alarm_type": by_type,
        }
        profile.recommended_config = recommended
        profile.status = "recommended" if reasons else "insufficient_samples"
        profile.reason = ",".join(reasons) if reasons else "needs_more_labelled_samples"
        profile.updated_at = datetime.now()
        return profile

    def apply(self, elevator) -> RecognitionProfile:
        profile = getattr(elevator, "recognition_profile", None)
        if profile is None or profile.recommended_config is None:
            raise ValueError("recognition_profile_recommendation_missing")
        profile.previous_config = ElevatorConfig.from_dict(elevator.config.to_dict())
        elevator.config = ElevatorConfig.from_dict(profile.recommended_config.to_dict())
        profile.version += 1
        profile.status = "applied"
        profile.updated_at = datetime.now()
        profile.history.append({
            "version": profile.version,
            "action": "apply",
            "at": profile.updated_at.isoformat(),
            "config": elevator.config.to_dict(),
        })
        profile.history = profile.history[-10:]
        return profile

    def rollback(self, elevator) -> RecognitionProfile:
        profile = getattr(elevator, "recognition_profile", None)
        if profile is None or profile.previous_config is None:
            raise ValueError("recognition_profile_rollback_missing")
        current = ElevatorConfig.from_dict(elevator.config.to_dict())
        elevator.config = ElevatorConfig.from_dict(profile.previous_config.to_dict())
        profile.previous_config = current
        profile.version += 1
        profile.status = "rolled_back"
        profile.updated_at = datetime.now()
        profile.history.append({
            "version": profile.version,
            "action": "rollback",
            "at": profile.updated_at.isoformat(),
            "config": elevator.config.to_dict(),
        })
        profile.history = profile.history[-10:]
        return profile
