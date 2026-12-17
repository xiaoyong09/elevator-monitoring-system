"""Optional smoking candidates. No writes to the elevator safety state machine."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import hashlib
import os
from pathlib import Path
import time

import cv2
import numpy as np
from pydantic import BaseModel, Field, model_validator
from typing import Literal


def _resolve_default_smoking_model() -> Path:
    relative = Path("assets/models/smoking/smoking.onnx")
    for env_key in ("ELEVATOR_MONITOR_RUNTIME_ROOT", "ELEVATOR_MONITOR_RESOURCE_ROOT"):
        root = str(os.environ.get(env_key) or "").strip()
        if root:
            candidate = Path(root) / relative
            if candidate.is_file():
                return candidate
    return Path(__file__).resolve().parents[2] / relative


DEFAULT_MODEL = _resolve_default_smoking_model()


class SmokingSettings(BaseModel):
    mode: Literal['off', 'observe', 'voice'] = 'off'
    model_path: str = Field(default='', max_length=1000)
    confidence: float = Field(default=.65, ge=.3, le=.99)
    interval_seconds: float = Field(default=1.0, ge=1, le=5)
    confirm_seconds: float = Field(default=2, ge=2, le=10)
    min_samples: int = Field(default=3, ge=3, le=10)
    cooldown_seconds: int = Field(default=120, ge=30, le=3600)
    clear_seconds: int = Field(default=8, ge=5, le=60)
    field_validated: bool = False

    @model_validator(mode='after')
    def voice_requires_review(self):
        if self.mode == 'voice' and not self.field_validated:
            raise ValueError('自动播音前须完成本机位静默复核和实际播音验证')
        return self

    def resolved_model(self):
        return Path(self.model_path).expanduser().resolve() if self.model_path else DEFAULT_MODEL


def settings_for(elevator):
    try:
        return SmokingSettings.model_validate(getattr(elevator.config, 'smoking', {}) or {})
    except (ValueError, TypeError):
        # A malformed legacy configuration must not interrupt safety monitoring.
        return SmokingSettings()


def parse_yolo_candidates(output, *, size=640, confidence=.65):
    """Explicit single-class YOLOv8/11 export [1,5,N] or [1,N,5]."""
    rows = np.asarray(output[0] if isinstance(output, (tuple, list)) else output)
    if rows.ndim == 3 and rows.shape[0] == 1:
        rows = rows[0]
    if rows.ndim != 2:
        raise ValueError('unsupported_smoking_model_output')
    if rows.shape[0] == 5:
        rows = rows.T
    if rows.shape[1] != 5:
        raise ValueError('expected_single_class_yolo_v8_output')
    boxes, scores = [], []
    for row in rows:
        if not np.isfinite(row).all() or not confidence <= float(row[4]) <= 1:
            continue
        x, y, w, h = map(float, row[:4])
        if w <= 0 or h <= 0:
            continue
        boxes.append([x-w/2, y-h/2, w, h]); scores.append(float(row[4]))
    if not boxes:
        return []
    indices = cv2.dnn.NMSBoxes(boxes, scores, confidence, .45)
    return [dict(box=boxes[int(i)], confidence=round(scores[int(i)], 4))
            for i in np.asarray(indices).reshape(-1)[:12]]


class SmokingModel:
    def __init__(self, path):
        blob = Path(path).read_bytes()
        self.sha256 = hashlib.sha256(blob).hexdigest()
        # Byte loading also supports Chinese Windows installation paths and
        # binds the evidence digest to the exact bytes used by the model.
        self.net = cv2.dnn.readNetFromONNX(np.frombuffer(blob, dtype=np.uint8))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)

    def detect(self, frame, people, confidence):
        detections = []
        prioritized = sorted(
            people,
            key=lambda item: float((item.get('box') or {}).get('width', 0) or 0)
            * float((item.get('box') or {}).get('height', 0) or 0),
            reverse=True,
        )
        for person in prioritized[:4]:
            box = person['box']; x, y, w, h = (int(box[k]) for k in ('x', 'y', 'width', 'height'))
            # Native upper-body crop improves scale; no hand-to-mouth-only rule.
            patch = frame[y:y+max(1, int(h*.5)), x:x+w]
            if patch.size == 0:
                continue
            ph, pw = patch.shape[:2]; scale = min(640/pw, 640/ph)
            sw, sh = max(1, round(pw*scale)), max(1, round(ph*scale))
            px, py = (640-sw)//2, (640-sh)//2
            canvas = np.full((640, 640, 3), 114, np.uint8)
            canvas[py:py+sh, px:px+sw] = cv2.resize(patch, (sw, sh))
            self.net.setInput(cv2.dnn.blobFromImage(canvas, 1/255, (640, 640), swapRB=True))
            for result in parse_yolo_candidates(self.net.forward(), confidence=confidence):
                bx, by, bw, bh = result['box']
                cx, cy = (bx+bw/2-px)/scale, (by+bh/2-py)/scale
                if not (0 <= cx < pw and 0 <= cy < min(ph, h*.45)):
                    continue
                left, top = max(0, (bx-px)/scale), max(0, (by-py)/scale)
                right, bottom = min(pw, (bx+bw-px)/scale), min(ph, (by+bh-py)/scale)
                if right <= left or bottom <= top:
                    continue
                detections.append(dict(track_id=person['track_id'], confidence=result['confidence'],
                    box=dict(x=int(x+left), y=int(y+top), width=max(1, int(right-left)), height=max(1, int(bottom-top)))))
        return detections


def smoking_worker(incoming, outgoing):
    """One low-priority process for all cameras; OpenCV threading is child-only."""
    import os
    if os.name == 'nt':
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    else:
        try: os.nice(10)
        except OSError: pass
    cv2.setNumThreads(1)
    model, loaded_path = None, None
    while True:
        job = incoming.get()
        if job is None:
            return
        try:
            start = time.monotonic()
            if time.time()-job['source_time'] > 3:
                raise ValueError('source_expired')
            key = (job['model_path'], job.get('model_revision'))
            if loaded_path != key:
                model = SmokingModel(job['model_path']); loaded_path = key
            detections = model.detect(job['frame'], job['people'], job['confidence'])
            outgoing.put(dict(detections=detections, model_sha256=model.sha256,
                              inference_ms=round((time.monotonic()-start)*1000, 2)))
        except Exception:
            # Do not expose model paths or raw third-party errors through APIs.
            outgoing.put(dict(error='model_or_inference_unavailable'))


@dataclass
class SmokingConsensus:
    tracks: dict = field(default_factory=dict)
    last_source: float = 0
    last_event_monotonic: float = -math.inf

    def reset(self):
        self.tracks.clear(); self.last_source = 0

    def observe(self, source_time, detections, settings, *, now=None):
        now = time.monotonic() if now is None else now
        if source_time <= self.last_source:
            return None
        if self.last_source and source_time-self.last_source > max(2.5, settings.interval_seconds*1.8):
            self.tracks.clear()
        self.last_source = source_time
        seen = {str(item['track_id']) for item in detections}
        window_seconds = max(settings.confirm_seconds + 4.0, settings.interval_seconds * (settings.min_samples + 2))
        for key in list(self.tracks):
            track = self.tracks[key]
            if source_time-track['last'] >= settings.clear_seconds:
                del self.tracks[key]
            elif key not in seen:
                track['misses'] = int(track.get('misses', 0) or 0) + 1
                # Tolerate at most one brief occlusion frame once at least 2 hits exist;
                # an isolated single-frame blip or 2+ consecutive misses reset history.
                if len(track.get('hits', ())) < 2 or track['misses'] > 1:
                    track['hits'] = []
        for key in seen:
            track = self.tracks.setdefault(key, dict(last=source_time, hits=[], misses=0, latched=False))
            track['last'] = source_time
            track['misses'] = 0
            hits = [ts for ts in track.get('hits', []) if source_time - ts <= window_seconds]
            hits.append(source_time)
            track['hits'] = hits
            if (not track['latched'] and len(hits) >= settings.min_samples
                    and source_time - hits[0] >= settings.confirm_seconds):
                track['latched'] = True
                if now-self.last_event_monotonic < settings.cooldown_seconds:
                    continue
                self.last_event_monotonic = now
                return dict(track_id=key, observation_count=len(hits),
                    first_observed_at=hits[0], confirmed_source_at=source_time,
                    candidate_detections=[d for d in detections if str(d['track_id']) == key],
                    kind='suspected_smoking', decision_basis='specialist_model_upper_body_temporal_consensus',
                    limitations='疑似吸烟候选；未证明点燃、口鼻接触或电子烟，非火灾报警')
        return None
