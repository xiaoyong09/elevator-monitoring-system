"""Temporal evidence consensus used before safety state transitions."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import time
import math
from typing import Any


def ai_observation_time(ai: dict[str, Any], max_age: float, *, now: float | None = None) -> float | None:
    """Validate the source image time, not just when slow inference completed."""
    if ai.get("status") != "inferred":
        return None
    now = time.time() if now is None else now
    try:
        captured = float(ai["submitted_at"])
        completed = float(ai["updated_at"])
        if not all(math.isfinite(value) for value in (captured, completed)):
            return None
        if not 0 < captured <= completed <= now:
            return None
        if now - captured > max(0.1, float(max_age)):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return captured


@dataclass
class EvidenceConsensusConfig:
    short_window_seconds: float = 3.0
    short_min_positive_ratio: float = 0.6
    short_min_samples: int = 2
    review_window_seconds: float = 8.0
    review_min_positive_ratio: float = 0.7
    review_min_samples: int = 3
    ai_result_max_age_seconds: float = 3.0
    person_hold_seconds: float = 3.0


class EvidenceConsensus:
    """Converts noisy positive occupancy observations into a stable candidate."""

    def __init__(self, config: EvidenceConsensusConfig | None = None):
        self.config = config or EvidenceConsensusConfig()
        self._samples: deque[tuple[float, str]] = deque()
        self._last_observation_at = 0.0
        self._positive_since: float | None = None
        self._last_confirmed_person_at: float | None = None
        self._established_person = False

    def reset(self) -> None:
        self._samples.clear()
        self._last_observation_at = 0.0
        self._positive_since = None
        self._last_confirmed_person_at = None
        self._established_person = False

    def update(self, occupancy: dict[str, Any] | None, *, evidence_valid: bool = True) -> dict[str, Any]:
        now = time.time()
        score = occupancy or {}
        ai = score.get("ai") or {}
        observed_at = ai_observation_time(ai, self.config.ai_result_max_age_seconds, now=now)
        if not evidence_valid or score.get("source") != "ai_model" or observed_at is None:
            self.reset()
            reason = ("scene_or_door_evidence_invalid" if not evidence_valid else
                      "person_model_source_required" if score.get("source") != "ai_model" else
                      "ai_source_timestamp_expired_or_invalid")
            return self._result("unavailable", ai_fresh=False, reason=reason)
        if observed_at < self._last_observation_at:
            self.reset()
            return self._result("unavailable", ai_fresh=False, reason="ai_timestamp_regressed")
        if self._last_observation_at and observed_at - self._last_observation_at > self.config.ai_result_max_age_seconds:
            self.reset()
        observation_state = str(score.get("state") or "unknown").lower()
        if observation_state not in {"person", "none", "uncertain"}:
            self.reset()
            return self._result("unavailable", ai_fresh=False, reason="occupancy_state_invalid")
        new_observation = observed_at > self._last_observation_at
        if new_observation:
            self._samples.append((observed_at, observation_state))
            self._last_observation_at = observed_at
        self._prune(now)
        positives = [timestamp for timestamp, state in self._samples if state == "person"]
        if not positives:
            self._positive_since = None
        elif self._positive_since is None:
            self._positive_since = positives[0]
        person_seen = observation_state == "person"
        short_ratio, short_count = self._ratio(self.config.short_window_seconds, now)
        review_ratio, review_count = self._ratio(self.config.review_window_seconds, now)
        # Require distinct source images spanning time. Reading the same async
        # result at video FPS must not turn one detection into a confirmation.
        positive_duration = observed_at - self._positive_since if self._positive_since is not None else 0.0
        trailing_empty = []
        for timestamp, state in reversed(self._samples):
            if state != "none":
                break
            trailing_empty.append(timestamp)
        empty_confirmed = (
            len(trailing_empty) >= 3
            and trailing_empty[0] - trailing_empty[-1] >= min(2.0, self.config.short_window_seconds)
        )
        held = bool(not person_seen and self._last_confirmed_person_at is not None
                    and 0 <= observed_at - self._last_confirmed_person_at <= self.config.person_hold_seconds)
        if held:
            empty_confirmed = False
        recent_positives = []
        for timestamp, state in reversed(self._samples):
            if state != 'person':
                break
            recent_positives.append(timestamp)
        restored_person = bool(self._established_person and person_seen
            and len(recent_positives) >= 2 and recent_positives[0]-recent_positives[-1] >= .5
            and self._last_confirmed_person_at is not None
            and observed_at-self._last_confirmed_person_at <= self.config.review_window_seconds)
        if (
            restored_person or (person_seen
            and positive_duration >= self.config.review_window_seconds
            and review_count >= max(1, int(self.config.review_min_samples))
            and review_ratio >= self.config.review_min_positive_ratio)
        ):
            state = "confirmed"
            self._last_confirmed_person_at = observed_at
            self._established_person = True
        elif (
            person_seen
            and short_count >= max(1, int(self.config.short_min_samples))
            and short_ratio >= self.config.short_min_positive_ratio
        ):
            state = "reviewing"
        elif person_seen:
            state = "observing"
        else:
            state = "held" if held else "empty" if empty_confirmed else "idle"
        if empty_confirmed:
            self._positive_since = None
            self._last_confirmed_person_at = None
            self._established_person = False
            self._samples = deque((timestamp, value) for timestamp, value in self._samples if value == "none")
        return self._result(
            state,
            short_ratio=short_ratio,
            review_ratio=review_ratio,
            sample_count=len(self._samples),
            ai_fresh=True,
            new_observation=new_observation,
            positive_duration_seconds=positive_duration,
            empty_confirmed=empty_confirmed,
            held=held,
            hold_age_seconds=(observed_at - self._last_confirmed_person_at
                              if held else 0.0),
        )

    def _prune(self, now: float) -> None:
        keep_after = now - max(1.0, float(self.config.review_window_seconds))
        while self._samples and self._samples[0][0] < keep_after:
            self._samples.popleft()

    def _ratio(self, window: float, now: float) -> tuple[float, int]:
        since = now - max(0.1, float(window))
        values = [state == "person" for timestamp, state in self._samples if timestamp >= since]
        return (sum(values) / len(values), len(values)) if values else (0.0, 0)

    def _is_ai_fresh(self, score: dict[str, Any], *, now_wall: float) -> bool:
        ai = score.get("ai") if isinstance(score, dict) else None
        return isinstance(ai, dict) and ai_observation_time(ai, self.config.ai_result_max_age_seconds, now=now_wall) is not None

    def _result(self, state: str, **details: Any) -> dict[str, Any]:
        return {
            "state": state,
            "confirmed": state == "confirmed",
            "reviewing": state == "reviewing",
            "observing": state == "observing",
            "empty_confirmed": False,
            **{key: round(value, 4) if isinstance(value, float) else value for key, value in details.items()},
        }
