"""Door-state detection with explicit evidence states."""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

import cv2
import numpy as np


@dataclass
class DoorROI:
    x: int
    y: int
    width: int
    height: int

    def to_slice(self):
        return slice(self.y, self.y + self.height), slice(self.x, self.x + self.width)


class DoorState(str, Enum):
    CLOSED = "closed"
    OPENING = "opening"
    OPEN = "open"
    CLOSING = "closing"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class DoorDetection:
    state: DoorState
    variance: float
    edge_ratio: float = 0.0
    evidence_valid: bool = True
    reason: str = ""

    @property
    def is_open(self) -> bool:
        # The legacy boolean remains true through a confirmed closing phase.
        return self.state in {DoorState.OPEN, DoorState.CLOSING}


class DoorDetector:
    """Base door detector using variance plus temporal hysteresis."""

    def __init__(
        self,
        roi: Optional[DoorROI] = None,
        variance_threshold: float = 500.0,
        close_threshold_ratio: float = 0.75,
        close_variance_threshold: Optional[float] = None,
        consecutive_frames: int = 5,
        min_area: int = 100,
    ):
        self.roi = roi or DoorROI(x=0, y=0, width=50, height=200)
        self.variance_threshold = float(variance_threshold)
        self.close_threshold_ratio = float(close_threshold_ratio)
        self.close_variance_threshold = close_variance_threshold
        self.consecutive_frames = max(1, int(consecutive_frames))
        self.min_area = int(min_area)
        self._consecutive_open = 0
        self._consecutive_closed = 0
        self._last_variance = 0.0
        self._is_closed = True
        self._last_detection = DoorDetection(
            DoorState.UNKNOWN, 0.0, evidence_valid=False, reason="not_sampled"
        )

    def _get_close_threshold(self) -> float:
        if self.close_variance_threshold is not None:
            return float(self.close_variance_threshold)
        return float(self.variance_threshold) * self.close_threshold_ratio

    def _is_variance_open(self, variance: float) -> bool:
        threshold = self.variance_threshold if self._is_closed else self._get_close_threshold()
        return variance > threshold

    def detect(self, frame: np.ndarray) -> Tuple[bool, float]:
        detection = self.detect_state(frame)
        return detection.is_open, detection.variance

    def detect_state(self, frame: np.ndarray) -> DoorDetection:
        gray = self._extract_gray(frame)
        if gray is None:
            return self._invalid_detection("frame_empty_or_door_roi_invalid")
        variance = float(np.var(gray))
        self._last_variance = variance
        return self._apply_observation(is_open=self._is_variance_open(variance), variance=variance)

    def _extract_gray(self, frame: Optional[np.ndarray]) -> Optional[np.ndarray]:
        if frame is None or frame.size == 0:
            return None
        h, w = frame.shape[:2]
        x1, y1 = max(0, self.roi.x), max(0, self.roi.y)
        x2 = min(w, self.roi.x + self.roi.width)
        y2 = min(h, self.roi.y + self.roi.height)
        if x2 <= x1 or y2 <= y1 or (x2 - x1) * (y2 - y1) < self.min_area:
            return None
        return cv2.cvtColor(frame[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)

    def _invalid_detection(self, reason: str) -> DoorDetection:
        self._last_detection = DoorDetection(
            DoorState.UNKNOWN, 0.0, evidence_valid=False, reason=reason
        )
        return self._last_detection

    def _apply_observation(
        self,
        *,
        is_open: bool,
        variance: float,
        edge_ratio: float = 0.0,
    ) -> DoorDetection:
        """Confirm raw evidence and surface a pending state transition."""
        if is_open:
            self._consecutive_open += 1
            self._consecutive_closed = 0
            if self._consecutive_open >= self.consecutive_frames:
                self._is_closed = False
                state = DoorState.OPEN
            elif self._is_closed:
                state = DoorState.OPENING
            else:
                state = DoorState.OPEN
        else:
            self._consecutive_closed += 1
            self._consecutive_open = 0
            if self._consecutive_closed >= self.consecutive_frames:
                self._is_closed = True
                state = DoorState.CLOSED
            elif not self._is_closed:
                state = DoorState.CLOSING
            else:
                state = DoorState.CLOSED

        self._last_detection = DoorDetection(
            state=state,
            variance=float(variance),
            edge_ratio=float(edge_ratio),
            evidence_valid=True,
        )
        return self._last_detection

    def set_roi(self, roi: DoorROI):
        self.roi = roi
        self.reset()

    def set_threshold(self, threshold: float):
        self.variance_threshold = float(threshold)

    def reset(self):
        self._consecutive_open = 0
        self._consecutive_closed = 0
        self._is_closed = True
        self._last_variance = 0.0
        self._last_detection = DoorDetection(
            DoorState.UNKNOWN, 0.0, evidence_valid=False, reason="reset"
        )

    def get_status(self) -> dict:
        return {
            "is_door_open": self._last_detection.is_open,
            "state": self._last_detection.state.value,
            "evidence_valid": self._last_detection.evidence_valid,
            "reason": self._last_detection.reason,
            "variance": self._last_variance,
            "edge_ratio": self._last_detection.edge_ratio,
            "threshold": self.variance_threshold,
            "close_threshold": self._get_close_threshold(),
            'hysteresis_band': self._get_close_threshold() < self._last_detection.variance <= self.variance_threshold,
            'variance_evidence': ('open' if self._last_detection.variance > self.variance_threshold else
                                  'closed' if self._last_detection.variance <= self._get_close_threshold() else 'hysteresis'),
            'requires_temporal_confirmation': True,
            "consecutive_open": self._consecutive_open,
            "consecutive_closed": self._consecutive_closed,
            "roi": {
                "x": self.roi.x,
                "y": self.roi.y,
                "width": self.roi.width,
                "height": self.roi.height,
            },
        }


class AdaptiveDoorDetector(DoorDetector):
    """Variance detector with optional runtime calibration and edge evidence."""

    def __init__(self, runtime_adaptive_threshold: bool = False, **kwargs):
        super().__init__(**kwargs)
        self._variance_history: list[float] = []
        self._history_size = 30
        self._baseline_variance = 0.0
        self._is_calibrated = False
        self.runtime_adaptive_threshold = bool(runtime_adaptive_threshold)

    def detect(self, frame: np.ndarray, calibrate: bool = False) -> Tuple[bool, float]:
        detection = self.detect_state(frame, calibrate=calibrate)
        return detection.is_open, detection.variance

    def detect_state(self, frame: np.ndarray, calibrate: bool = False) -> DoorDetection:
        gray = self._extract_gray(frame)
        if gray is None:
            return self._invalid_detection("frame_empty_or_door_roi_invalid")

        variance = float(np.var(gray))
        self._last_variance = variance
        self._variance_history.append(variance)
        if len(self._variance_history) > self._history_size:
            self._variance_history.pop(0)

        if (calibrate or self.runtime_adaptive_threshold) and len(self._variance_history) >= self._history_size:
            self._baseline_variance = min(self._variance_history) * 1.5
            self.variance_threshold = max(self._baseline_variance, 200.0)
            self._is_calibrated = True

        edges = cv2.Canny(gray, 50, 150)
        edge_ratio = float(np.sum(edges > 0) / edges.size)
        is_open = self._is_variance_open(variance) or edge_ratio > 0.3
        return self._apply_observation(
            is_open=is_open,
            variance=variance,
            edge_ratio=edge_ratio,
        )

    def get_calibration_status(self) -> dict:
        return {
            "is_calibrated": self._is_calibrated,
            "baseline_variance": self._baseline_variance,
            "current_threshold": self.variance_threshold,
            "variance_history_size": len(self._variance_history),
        }
