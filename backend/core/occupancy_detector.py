from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

import cv2
import numpy as np

from .roi_manager import ROI


class OccupancyState(str, Enum):
    UNKNOWN = "unknown"
    NONE = "none"
    UNCERTAIN = "uncertain"
    PERSON = "person"


@dataclass
class OccupancyConfig:
    diff_threshold: int = 35
    min_foreground_ratio: float = 0.025
    min_contour_area_ratio: float = 0.018
    person_confirm_seconds: float = 1.0
    baseline_update_alpha: float = 0.02
    baseline_settle_seconds: float = 2.0
    baseline_sample_count: int = 3


class OccupancyDetector:
    """Cabin occupancy detector for the elevator cabin ROI."""

    def __init__(
        self,
        *,
        person_confirm_seconds: float | None = None,
        config: OccupancyConfig | None = None,
    ):
        self.config = config or OccupancyConfig()
        if person_confirm_seconds is not None:
            self.config.person_confirm_seconds = float(person_confirm_seconds)
        self._baseline_gray: Optional[np.ndarray] = None
        self._person_seconds = 0.0
        self._seen_confirmed_door_open = False
        self._closed_after_open_seconds = 0.0
        self._baseline_samples: list[np.ndarray] = []
        self._baseline_status = "waiting_for_open_close"
        self._lifecycle_observed = False

    def reset(self):
        self._baseline_gray = None
        self._person_seconds = 0.0
        self._seen_confirmed_door_open = False
        self._closed_after_open_seconds = 0.0
        self._baseline_samples = []
        self._baseline_status = "waiting_for_open_close"
        self._lifecycle_observed = False

    def observe_door_state(
        self,
        door_state: str,
        *,
        evidence_valid: bool = True,
        delta_seconds: float = 1.0,
    ):
        """Only allow a new cabin baseline after a valid open-close lifecycle."""
        self._lifecycle_observed = True
        normalized = str(door_state or "").strip().lower()
        if not evidence_valid or normalized not in {"open", "closed"}:
            if self._baseline_gray is None:
                self._baseline_status = "waiting_for_stable_door_evidence"
            return

        if normalized == "open":
            self._seen_confirmed_door_open = True
            self._closed_after_open_seconds = 0.0
            self._baseline_samples = []
            self._baseline_gray = None
            self._baseline_status = "waiting_for_door_close"
            self._reset_candidate_timers()
            return

        if self._seen_confirmed_door_open and self._baseline_gray is None:
            self._closed_after_open_seconds += max(0.0, float(delta_seconds or 0.0))
            self._baseline_status = "waiting_for_empty_settle"

    def update(
        self,
        frame: np.ndarray,
        detection_roi: Optional[ROI],
        *,
        mask: Optional[np.ndarray] = None,
        delta_seconds: float = 1.0,
        empty_verified: bool = False,
    ) -> dict[str, Any]:
        if detection_roi is None:
            return self._result(OccupancyState.UNKNOWN, 0.0, "detection_roi_missing")
        if frame is None or frame.size == 0:
            return self._result(OccupancyState.UNKNOWN, 0.0, "frame_empty")

        h, w = frame.shape[:2]
        x1 = max(0, detection_roi.x)
        y1 = max(0, detection_roi.y)
        x2 = min(w, detection_roi.x + detection_roi.width)
        y2 = min(h, detection_roi.y + detection_roi.height)
        if x2 <= x1 or y2 <= y1:
            return self._result(OccupancyState.UNKNOWN, 0.0, "detection_roi_invalid")

        roi_frame = frame[y1:y2, x1:x2]
        raw_gray = cv2.cvtColor(roi_frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(raw_gray, (5, 5), 0)
        roi_mask = self._clip_mask(mask, x1, y1, x2, y2)
        valid_area = int(np.sum(roi_mask > 0)) if roi_mask is not None else int(gray.size)
        texture_features = self._texture_features(raw_gray)

        if valid_area <= 0:
            self._reset_candidate_timers()
            return self._result(
                OccupancyState.UNKNOWN if self._lifecycle_observed else OccupancyState.NONE,
                0.0,
                "masked_out",
                features={**texture_features, "valid_area": 0, "foreground_ratio": 0.0},
            )

        if self._baseline_gray is None or self._baseline_gray.shape != gray.shape:
            return self._capture_verified_baseline(
                gray,
                valid_area=valid_area,
                texture_features=texture_features,
                empty_verified=empty_verified,
            )

        diff = cv2.absdiff(self._baseline_gray, gray)
        if roi_mask is not None:
            diff = cv2.bitwise_and(diff, diff, mask=roi_mask)
        _, foreground = cv2.threshold(diff, self.config.diff_threshold, 255, cv2.THRESH_BINARY)
        foreground = cv2.morphologyEx(foreground, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        foreground = cv2.morphologyEx(foreground, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

        foreground_pixels = int(np.sum(foreground > 0))
        foreground_ratio = float(foreground_pixels / valid_area)
        contours, _ = cv2.findContours(foreground, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contour_stats = self._largest_contour_stats(contours, gray.shape)
        person_like = self._is_person_like(contour_stats)
        object_like = bool(
            foreground_ratio >= self.config.min_foreground_ratio
            or contour_stats["area_ratio"] >= self.config.min_contour_area_ratio
        )
        features = {
            **texture_features,
            "baseline_status": self._baseline_status,
            "valid_area": valid_area,
            "foreground_ratio": round(foreground_ratio, 4),
            "largest_area_ratio": round(contour_stats["area_ratio"], 4),
            "largest_box": contour_stats["box"],
            "person_like": person_like,
        }

        if person_like:
            self._person_seconds += delta_seconds
            confidence = min(1.0, 0.55 + contour_stats["height_ratio"] * 0.3 + foreground_ratio)
            if self._person_seconds >= self.config.person_confirm_seconds:
                return self._result(OccupancyState.PERSON, confidence, "person_like_foreground", features=features)
            return self._result(OccupancyState.UNCERTAIN, confidence * 0.7, "person_candidate_pending", features=features)

        self._person_seconds = 0.0
        if object_like:
            confidence = min(1.0, 0.35 + foreground_ratio + contour_stats["area_ratio"] * 2.0)
            return self._result(OccupancyState.UNCERTAIN, confidence * 0.8, "object_candidate_pending", features=features)

        if empty_verified:
            self._update_baseline(gray, roi_mask)
        return self._result(OccupancyState.NONE, 0.0, "matches_empty_baseline", features=features)

    def _clip_mask(self, mask: Optional[np.ndarray], x1: int, y1: int, x2: int, y2: int) -> Optional[np.ndarray]:
        if mask is None or mask.size == 0:
            return None
        if mask.shape[:2] < (y2, x2):
            return None
        return mask[y1:y2, x1:x2].astype(np.uint8)

    def _texture_features(self, gray: np.ndarray) -> dict[str, Any]:
        if gray.size == 0:
            return {"std": 0.0, "edge_ratio": 0.0, "contrast": 0.0, "area": 0}
        std_val = float(np.std(gray))
        p10, p90 = np.percentile(gray, [10, 90])
        contrast = float(p90 - p10)
        edges = cv2.Canny(gray, 50, 150)
        edge_ratio = float(np.sum(edges > 0) / edges.size)
        return {
            "std": round(std_val, 4),
            "edge_ratio": round(edge_ratio, 4),
            "contrast": round(contrast, 4),
            "area": int(gray.size),
        }

    def _largest_contour_stats(self, contours, roi_shape: tuple[int, int]) -> dict[str, Any]:
        roi_h, roi_w = roi_shape[:2]
        roi_area = max(1, roi_h * roi_w)
        if not contours:
            return {
                "area": 0.0,
                "area_ratio": 0.0,
                "height_ratio": 0.0,
                "width_ratio": 0.0,
                "box": None,
            }

        largest = max(contours, key=cv2.contourArea)
        area = float(cv2.contourArea(largest))
        x, y, w, h = cv2.boundingRect(largest)
        return {
            "area": area,
            "area_ratio": area / roi_area,
            "height_ratio": h / max(1, roi_h),
            "width_ratio": w / max(1, roi_w),
            "box": {"x": int(x), "y": int(y), "width": int(w), "height": int(h)},
        }

    def _is_person_like(self, stats: dict[str, Any]) -> bool:
        height_ratio = float(stats.get("height_ratio", 0.0) or 0.0)
        width_ratio = float(stats.get("width_ratio", 0.0) or 0.0)
        area_ratio = float(stats.get("area_ratio", 0.0) or 0.0)
        if area_ratio < self.config.min_contour_area_ratio:
            return False
        return bool(height_ratio >= 0.45 and 0.10 <= width_ratio <= 0.55)

    def _update_baseline(self, gray: np.ndarray, mask: Optional[np.ndarray]):
        if self._baseline_gray is None:
            self._baseline_gray = gray.copy()
            return
        updated = cv2.addWeighted(
            self._baseline_gray,
            1.0 - self.config.baseline_update_alpha,
            gray,
            self.config.baseline_update_alpha,
            0,
        )
        if mask is None:
            self._baseline_gray = updated
            return
        keep = mask > 0
        self._baseline_gray[keep] = updated[keep]

    def _capture_verified_baseline(
        self,
        gray: np.ndarray,
        *,
        valid_area: int,
        texture_features: dict[str, Any],
        empty_verified: bool,
    ) -> dict[str, Any]:
        if not empty_verified:
            self._baseline_samples = []
            self._baseline_status = "waiting_for_model_verified_empty"
            return self._result(
                OccupancyState.UNKNOWN, 0.0, "baseline_empty_not_verified",
                features={**texture_features, "valid_area": valid_area, "baseline_status": self._baseline_status},
            )
        if not self._lifecycle_observed:
            self._baseline_gray = gray.copy()
            self._baseline_status = "legacy_direct_baseline"
            self._reset_candidate_timers()
            return self._result(
                OccupancyState.NONE,
                0.0,
                "baseline_initialized",
                features={**texture_features, "valid_area": valid_area, "foreground_ratio": 0.0, "baseline_status": self._baseline_status},
            )
        if not self._seen_confirmed_door_open:
            return self._result(
                OccupancyState.UNKNOWN,
                0.0,
                "baseline_waiting_for_open_close",
                features={**texture_features, "valid_area": valid_area, "foreground_ratio": 0.0, "baseline_status": self._baseline_status},
            )
        if self._closed_after_open_seconds < self.config.baseline_settle_seconds:
            return self._result(
                OccupancyState.UNKNOWN,
                0.0,
                "baseline_waiting_for_settle",
                features={**texture_features, "valid_area": valid_area, "foreground_ratio": 0.0, "baseline_status": self._baseline_status},
            )

        self._baseline_samples.append(gray.copy())
        sample_count = max(1, int(self.config.baseline_sample_count))
        if len(self._baseline_samples) < sample_count:
            return self._result(
                OccupancyState.UNKNOWN,
                0.0,
                "baseline_collecting_samples",
                features={**texture_features, "valid_area": valid_area, "foreground_ratio": 0.0, "baseline_status": self._baseline_status},
            )

        self._baseline_gray = np.median(np.stack(self._baseline_samples), axis=0).astype(np.uint8)
        self._baseline_samples = []
        self._baseline_status = "verified_after_open_close"
        self._reset_candidate_timers()
        return self._result(
            OccupancyState.NONE,
            0.0,
            "baseline_verified_after_open_close",
            features={**texture_features, "valid_area": valid_area, "foreground_ratio": 0.0, "baseline_status": self._baseline_status},
        )

    def get_baseline_status(self) -> dict[str, Any]:
        return {
            "verified": self._baseline_gray is not None,
            "status": self._baseline_status,
            "seen_confirmed_door_open": self._seen_confirmed_door_open,
            "lifecycle_observed": self._lifecycle_observed,
            "closed_after_open_seconds": round(self._closed_after_open_seconds, 2),
        }

    def _reset_candidate_timers(self):
        self._person_seconds = 0.0

    def _result(
        self,
        state: OccupancyState,
        confidence: float,
        reason: str,
        *,
        features: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        return {
            "state": state.value,
            "detected": state == OccupancyState.PERSON,
            "confidence": round(float(confidence), 4),
            "reason": reason,
            "features": features or {"reason": reason},
        }
