"""Static foreground against an operator-verified empty doorway, never class labels."""
from __future__ import annotations
import json
from pathlib import Path
import threading

import cv2
import numpy as np


class DoorwayObstruction:
    def __init__(self, baseline_path: Path | None = None):
        self.path = baseline_path
        self.reference = None
        self.signature = None
        self.previous = None
        self.stationary_seconds = 0.0
        self.verified = False
        self._lock = threading.RLock()
        if self.path and self.path.is_file():
            try:
                with np.load(self.path, allow_pickle=False) as saved:
                    self.reference = saved['reference'].copy()
                    self.signature = json.loads(str(saved['signature'].item()))
                    self.verified = self.reference.shape == (64, 64)
            except (OSError, ValueError, KeyError):
                self.reference = None

    @staticmethod
    def geometry(frame, roi):
        if roi is None or frame is None or frame.size == 0:
            return None
        h, w = frame.shape[:2]
        if min(roi.x, roi.y) < 0 or roi.width < 4 or roi.height < 4 or roi.x + roi.width > w or roi.y + roi.height > h:
            return None
        return [h, w, roi.x, roi.y, roi.width, roi.height]

    @classmethod
    def patch(cls, frame, roi):
        signature = cls.geometry(frame, roi)
        if signature is None:
            return None, None
        gray = cv2.cvtColor(frame[roi.y:roi.y+roi.height, roi.x:roi.x+roi.width], cv2.COLOR_BGR2GRAY)
        return cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA), signature

    def capture_empty(self, frames, roi):
        patches, signature = [], None
        for frame in frames:
            patch, current = self.patch(frame, roi)
            if patch is None or (signature is not None and signature != current):
                raise ValueError('doorway_roi_invalid_or_resolution_changed')
            patches.append(patch)
            signature = current
        if len(patches) < 4:
            raise ValueError('doorway_baseline_samples_insufficient')
        reference = np.median(patches, axis=0).astype(np.uint8)
        if max(float(np.mean(cv2.absdiff(patch, reference) >= 20)) for patch in patches) >= .015:
            raise ValueError('doorway_baseline_not_stable')
        with self._lock:
            # Persist atomically before publishing a newly verified baseline.
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix('.tmp')
                with temporary.open('wb') as stream:
                    np.savez_compressed(stream, reference=reference, signature=json.dumps(signature))
                temporary.replace(self.path)
            self.reference, self.signature = reference, signature
            self.verified = True
            self.previous = None
            self.stationary_seconds = 0.0
        return {'verified': True, 'sample_count': len(patches), 'signature': signature}

    def invalidate(self):
        with self._lock:
            self.reference = self.signature = self.previous = None
            self.verified = False
            self.stationary_seconds = 0.0
            if self.path:
                self.path.unlink(missing_ok=True)

    def update(self, frame, roi, *, is_open, delta):
        with self._lock:
            signature = self.geometry(frame, roi)
            result = dict(configured=roi is not None, valid=signature is not None, active=False,
                          activity_ratio=0.0, target_ratio=0.0, stationary_target=False,
                          stationary_seconds=0.0, baseline_verified=self.verified,
                          baseline_required=not self.verified, reason='door_not_open' if not is_open else 'baseline_required',
                          roi=roi.to_dict() if roi is not None else None)
            if signature is None:
                self.previous = None
                self.stationary_seconds = 0
                result['reason'] = 'doorway_roi_missing' if roi is None else 'doorway_roi_invalid'
                return result
            if self.signature is not None and signature != self.signature:
                self.invalidate()
                result.update(baseline_verified=False, baseline_required=True, reason='baseline_geometry_changed')
            if not is_open:
                # Keep the verified *open/empty* reference over closed cycles.
                self.previous = None
                self.stationary_seconds = 0
                return result
            patch, _ = self.patch(frame, roi)
            active_ratio = float(np.mean(cv2.absdiff(self.previous, patch) >= 20)) if self.previous is not None else 0.0
            self.previous = patch
            active = active_ratio >= .03
            if not self.verified or self.reference is None:
                # An occupied first frame must never become a verified empty reference.
                result.update(active=active, activity_ratio=round(active_ratio, 4))
                return result
            # Compensate uniform exposure changes, then require a connected local
            # foreground region; a whole-image lighting shift isn't an obstacle.
            signed = patch.astype(np.float32) - self.reference.astype(np.float32)
            residual = np.abs(signed - np.clip(np.median(signed), -20, 20))
            foreground = (residual >= 25).astype(np.uint8)
            count, _, components, _ = cv2.connectedComponentsWithStats(foreground, connectivity=8)
            largest = max((int(components[i, cv2.CC_STAT_AREA]) for i in range(1, count)), default=0)
            ratio = float(np.mean(foreground))
            present = (
                ratio >= 0.025
                and largest >= 32
                and not (ratio > 0.92 and float(np.std(signed)) < 6.0)
            )
            stationary = present and not active
            self.stationary_seconds = self.stationary_seconds + max(0.0, delta) if stationary else 0.0
            result.update(active=active, activity_ratio=round(active_ratio, 4), target_ratio=round(ratio, 4),
                          target_present=present, stationary_target=stationary,
                          stationary_seconds=round(self.stationary_seconds, 3),
                          reason='active_crossing' if active else 'stationary_target' if stationary else 'quiet')
            return result


class FailedClosureEvidence:
    """Infer obstruction from repeated *failed* closures, not from invisible fruit pits."""
    def __init__(self):
        self.reset()

    def reset(self):
        self.phase = 'unknown'
        self.failures = 0
        self.elapsed = 0.0
        self.quiet = 0.0
        self.since_failure = 0.0
        self.alerted = False
        self.closing_seconds = 0.0

    def update(self, door_state, *, valid, traffic, delta, threshold=60):
        if not valid or door_state in {'unknown', 'closed'} or delta > 3:
            self.reset()
            return self.status()
        elapsed = max(0.0, float(delta))
        self.elapsed += elapsed
        self.since_failure += elapsed
        self.quiet = 0.0 if traffic else self.quiet + elapsed
        if self.since_failure > 120:
            self.failures = 0
        if door_state in {'opening', 'open'} and self.phase == 'closing' and self.closing_seconds >= .6:
            self.failures += 1
            self.since_failure = 0.0
        self.closing_seconds = self.closing_seconds + elapsed if door_state == 'closing' else 0.0
        if door_state in {'open', 'opening', 'closing'}:
            # Repeated closing frames retain the phase; opening after closing
            # counts a single rebound even when opening spans multiple frames.
            self.phase = door_state
        qualified = self.failures >= 3 and self.elapsed >= threshold and self.quiet >= 3
        fire = qualified and not self.alerted
        self.alerted = self.alerted or fire
        return {**self.status(), 'alert': fire}

    def status(self):
        return {'failed_closure_count': self.failures, 'unclosed_seconds': round(self.elapsed, 3),
                'quiet_seconds': round(self.quiet, 3), 'alert': False,
                'reason': 'repeated_failed_closure', 'object_identified': False}
