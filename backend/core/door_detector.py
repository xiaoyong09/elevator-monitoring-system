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
    template_similarity: Optional[float] = None
    occlusion_held: bool = False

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
        template_similarity: Optional[float] = None,
        occlusion_held: bool = False,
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
            template_similarity=template_similarity,
            occlusion_held=occlusion_held,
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
    """Variance + optional closed-door NCC template + bounded occlusion anti-flicker."""

    def __init__(
        self,
        runtime_adaptive_threshold: bool = False,
        closed_ncc_threshold: float = 0.85,
        open_ncc_threshold: float = 0.62,
        max_occlusion_hold_seconds: float = 4.0,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._variance_history: list[float] = []
        self._history_size = 30
        self._baseline_variance = 0.0
        self._is_calibrated = False
        self.runtime_adaptive_threshold = bool(runtime_adaptive_threshold)
        self.closed_ncc_threshold = float(closed_ncc_threshold)
        self.open_ncc_threshold = float(open_ncc_threshold)
        self.max_occlusion_hold_seconds = max(0.0, float(max_occlusion_hold_seconds))
        self._closed_reference: Optional[np.ndarray] = None
        self._reference_stats = None
        self._closed_reference_signature: Optional[tuple[int, int, int, int]] = None
        self._last_template_similarity: Optional[float] = None
        self._occlusion_hold_elapsed: float = 0.0
        self._last_occlusion_held: bool = False

    def set_roi(self, roi: DoorROI):
        new_sig = (int(roi.x), int(roi.y), int(roi.width), int(roi.height))
        if self._closed_reference_signature != new_sig:
            self.clear_closed_reference()
        super().set_roi(roi)

    def reset(self):
        super().reset()
        self._last_template_similarity = None
        self._occlusion_hold_elapsed = 0.0
        self._last_occlusion_held = False

    def clear_closed_reference(self):
        self._closed_reference = None
        self._reference_stats = None
        self._closed_reference_signature = None
        self._last_template_similarity = None

    def set_closed_reference(self, frame_or_gray: np.ndarray) -> bool:
        if frame_or_gray is None or frame_or_gray.size == 0:
            return False
        if frame_or_gray.ndim == 2:
            patch = cv2.resize(frame_or_gray, (64, 64), interpolation=cv2.INTER_AREA)
        else:
            gray = self._extract_gray(frame_or_gray)
            if gray is None:
                return False
            patch = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
        self._install_reference(patch.astype(np.uint8))
        self._closed_reference_signature = (
            int(self.roi.x), int(self.roi.y), int(self.roi.width), int(self.roi.height),
        )
        return True

    def capture_closed_reference(self, frames: list[np.ndarray]) -> dict:
        patches = []
        for frame in frames or []:
            gray = self._extract_gray(frame)
            if gray is not None:
                patches.append(cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA))
        if len(patches) < 3:
            return {"verified": False, "reason": "insufficient_valid_frames", "sample_count": len(patches)}
        reference = np.median(patches, axis=0).astype(np.uint8)
        max_change = max(float(np.mean(cv2.absdiff(p, reference) >= 24)) for p in patches)
        if max_change >= 0.08:
            return {"verified": False, "reason": "closed_door_frames_unstable", "sample_count": len(patches)}
        self._install_reference(reference)
        self._closed_reference_signature = (
            int(self.roi.x), int(self.roi.y), int(self.roi.width), int(self.roi.height),
        )
        return {"verified": True, "sample_count": len(patches), "signature": list(self._closed_reference_signature)}

    def _install_reference(self, reference):
        ref = reference.astype(np.float32)
        mean = float(np.mean(ref))
        centered = ref - mean
        self._closed_reference = reference
        self._reference_stats = (mean, float(np.std(ref)), centered, np.sum(centered * centered))

    def _compute_template_ncc(self, gray: np.ndarray) -> Optional[float]:
        stats = self._reference_stats
        if stats is None:
            return None
        patch = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
        mean_r, std_r, r_zero, ref_energy = stats
        std_p = float(np.std(patch))
        mean_p = float(np.mean(patch))
        if std_p < 2.0 and std_r < 2.0:
            mean_diff = abs(mean_p - mean_r)
            return round(max(0.0, min(1.0, 1.0 - mean_diff / 255.0)), 4)
        if std_p < 2.0 or std_r < 2.0:
            mean_diff = abs(mean_p - mean_r)
            std_diff = abs(std_p - std_r)
            return round(max(0.0, 1.0 - (mean_diff + std_diff) / 80.0) * 0.5, 4)
        p_zero = patch - mean_p
        denom = float(np.sqrt(np.sum(p_zero * p_zero) * ref_energy))
        if denom < 1e-6:
            return 0.0
        ncc = float(np.sum(p_zero * r_zero) / denom)
        return round(max(-1.0, min(1.0, ncc)), 4)

    def detect(self, frame: np.ndarray, calibrate: bool = False) -> Tuple[bool, float]:
        detection = self.detect_state(frame, calibrate=calibrate)
        return detection.is_open, detection.variance

    def detect_state(
        self,
        frame: np.ndarray,
        calibrate: bool = False,
        person_occluding_door: bool = False,
        delta_seconds: float = 1.0,
    ) -> DoorDetection:
        gray = self._extract_gray(frame)
        if gray is None:
            self._last_occlusion_held = False
            self._occlusion_hold_elapsed = 0.0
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
        edge_ratio = float(np.count_nonzero(edges) / edges.size)
        ncc = self._compute_template_ncc(gray)
        self._last_template_similarity = ncc

        variance_open = self._is_variance_open(variance) or edge_ratio > 0.3
        if ncc is not None:
            if ncc >= self.closed_ncc_threshold:
                raw_open = False
            elif ncc < self.open_ncc_threshold:
                raw_open = True
            else:
                raw_open = variance_open
        else:
            raw_open = variance_open

        if (
            self._is_closed
            and person_occluding_door
            and raw_open
            and self._occlusion_hold_elapsed < self.max_occlusion_hold_seconds
        ):
            self._occlusion_hold_elapsed += max(0.0, float(delta_seconds or 0.0))
            self._last_occlusion_held = True
            self._last_detection = DoorDetection(
                state=DoorState.CLOSED,
                variance=float(variance),
                edge_ratio=float(edge_ratio),
                evidence_valid=True,
                reason="person_occluding_closed_door_held",
                template_similarity=ncc,
                occlusion_held=True,
            )
            return self._last_detection

        if not raw_open or not person_occluding_door or not self._is_closed:
            self._occlusion_hold_elapsed = 0.0
        self._last_occlusion_held = False

        return self._apply_observation(
            is_open=raw_open,
            variance=variance,
            edge_ratio=edge_ratio,
            template_similarity=ncc,
            occlusion_held=False,
        )

    def get_status(self) -> dict:
        status = super().get_status()
        status.update(
            {
                "closed_reference_configured": self._closed_reference is not None,
                "template_similarity": self._last_template_similarity,
                "occlusion_held": self._last_occlusion_held,
                "occlusion_hold_elapsed": round(self._occlusion_hold_elapsed, 3),
                "max_occlusion_hold_seconds": self.max_occlusion_hold_seconds,
            }
        )
        return status

    def get_calibration_status(self) -> dict:
        return {
            "is_calibrated": self._is_calibrated,
            "baseline_variance": self._baseline_variance,
            "current_threshold": self.variance_threshold,
            "variance_history_size": len(self._variance_history),
            "closed_reference_configured": self._closed_reference is not None,
            "closed_ncc_threshold": self.closed_ncc_threshold,
            "open_ncc_threshold": self.open_ncc_threshold,
        }
