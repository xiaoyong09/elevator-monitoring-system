"""Phase 2: E-bike cabin entry detection, voice deterrence & door-hold relay service."""

from __future__ import annotations

from collections import deque
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import tempfile
import threading
import time
from typing import Any, Callable

import httpx


# COCO defaults: class 1 = bicycle, class 3 = motorcycle (closest base classes for e-bikes/scooters)
DEFAULT_EBIKE_CLASS_IDS = (1, 3)


@dataclass
class EBikeSettings:
    enabled: bool = True
    confidence_threshold: float = 0.72
    class_ids: tuple[int, ...] = DEFAULT_EBIKE_CLASS_IDS
    min_confirm_frames: int = 5
    confirm_window_seconds: float = 5.0
    cooldown_seconds: float = 60.0
    voice_deterrence_enabled: bool = True
    voice_message: str = "检测到电动车或电瓶车进入电梯，为保障消防安全请立即推出，电梯门将保持开启。"
    relay_webhook_url: str = ""
    relay_hold_seconds: int = 15

    def normalized(self) -> "EBikeSettings":
        return EBikeSettings(
            enabled=bool(self.enabled),
            confidence_threshold=max(0.15, min(0.95, float(self.confidence_threshold))),
            class_ids=tuple(int(c) for c in (self.class_ids or DEFAULT_EBIKE_CLASS_IDS)),
            min_confirm_frames=max(1, min(20, int(self.min_confirm_frames))),
            confirm_window_seconds=max(0.5, min(30.0, float(self.confirm_window_seconds))),
            cooldown_seconds=max(5.0, min(3600.0, float(self.cooldown_seconds))),
            voice_deterrence_enabled=bool(self.voice_deterrence_enabled),
            voice_message=str(self.voice_message or "").strip() or EBikeSettings.voice_message,
            relay_webhook_url=str(self.relay_webhook_url or "").strip(),
            relay_hold_seconds=max(3, min(120, int(self.relay_hold_seconds))),
        )


@dataclass
class _ElevatorTracker:
    hits: deque[float] = field(default_factory=deque)
    last_triggered_at: float | None = None
    active: bool = False


class EBikeDetector:
    """Multi-frame state tracker that turns raw YOLO e-bike candidates into confirmed deterrence events."""

    def __init__(self, settings: EBikeSettings | None = None):
        self.settings = (settings or EBikeSettings()).normalized()
        self._lock = threading.Lock()
        self._trackers: dict[str, _ElevatorTracker] = {}

    def update_settings(self, settings: EBikeSettings) -> None:
        with self._lock:
            self.settings = settings.normalized()

    def evaluate_detections(
        self,
        elevator_id: str,
        detections: list[dict[str, Any]],
        *,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = float(now if now is not None else time.monotonic())
        with self._lock:
            cfg = self.settings
            if not cfg.enabled:
                return {"enabled": False, "matched": False, "triggered": False, "reason": "disabled"}

            allowed_classes = set(cfg.class_ids)
            matching = []
            for det in detections or []:
                label = str(det.get("label", "")).strip().lower()
                class_id = det.get("class_id")
                try:
                    conf = float(det.get("confidence", 0.0) or 0.0)
                except (TypeError, ValueError):
                    continue
                is_ebike_label = label in {"ebike", "electric_bicycle", "scooter"}
                try:
                    parsed_cls = int(class_id) if class_id is not None else None
                except (TypeError, ValueError):
                    parsed_cls = None
                is_ebike_class = parsed_cls is not None and parsed_cls in allowed_classes
                box = det.get("box")
                if isinstance(box, dict):
                    try:
                        bw = float(box.get("width", 0) or 0)
                        bh = float(box.get("height", 0) or 0)
                    except (TypeError, ValueError):
                        bw, bh = 0.0, 0.0
                    if bw < 24 or bh < 24:
                        continue
                if (is_ebike_label or is_ebike_class) and conf >= cfg.confidence_threshold:
                    matching.append({**det, "confidence": round(conf, 4)})

            if elevator_id not in self._trackers and len(self._trackers) >= 1000:
                oldest_key = next(iter(self._trackers))
                self._trackers.pop(oldest_key, None)
            tracker = self._trackers.setdefault(elevator_id, _ElevatorTracker())
            cutoff = ts - cfg.confirm_window_seconds
            while tracker.hits and tracker.hits[0] < cutoff:
                tracker.hits.popleft()

            if not matching:
                if not tracker.hits:
                    tracker.active = False
                return {
                    "enabled": True,
                    "matched": False,
                    "confirmed": False,
                    "triggered": False,
                    "hit_count": len(tracker.hits),
                    "required_frames": cfg.min_confirm_frames,
                    "detections": [],
                }

            tracker.hits.append(ts)
            confirmed = len(tracker.hits) >= cfg.min_confirm_frames
            cooldown_active = (
                tracker.last_triggered_at is not None
                and (ts - tracker.last_triggered_at) < cfg.cooldown_seconds
            )

            triggered = False
            if confirmed and not cooldown_active:
                tracker.last_triggered_at = ts
                tracker.active = True
                tracker.hits.clear()
                triggered = True

            return {
                "enabled": True,
                "matched": True,
                "confirmed": confirmed,
                "triggered": triggered,
                "cooldown_active": cooldown_active,
                "hit_count": len(tracker.hits) if not triggered else cfg.min_confirm_frames,
                "required_frames": cfg.min_confirm_frames,
                "detections": matching,
                "voice_deterrence": triggered and cfg.voice_deterrence_enabled,
                "voice_message": cfg.voice_message if (triggered and cfg.voice_deterrence_enabled) else "",
                "relay_hold_seconds": cfg.relay_hold_seconds if (triggered and cfg.relay_webhook_url) else 0,
                "_settings_snapshot": cfg,
            }


class EBikeService:
    """Persists e-bike detection settings, dispatches door-hold relay webhooks & tracks recent alerts."""

    def __init__(self, runtime_root: Path | str):
        self.runtime_root = Path(runtime_root)
        self.config_path = self.runtime_root / "data" / "ebike_config.json"
        self._lock = threading.Lock()
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=50)
        self.detector = EBikeDetector(self.get_settings())

    def _read_settings_locked(self) -> EBikeSettings:
        if not self.config_path.is_file():
            return EBikeSettings(enabled=False)
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return EBikeSettings()
        allowed = {k: raw[k] for k in EBikeSettings().__dict__.keys() if k in (raw or {})}
        return EBikeSettings(**allowed).normalized()

    def get_settings(self) -> EBikeSettings:
        with self._lock:
            return self._read_settings_locked()

    def update_settings(self, updates: dict[str, Any]) -> EBikeSettings:
        with self._lock:
            current = asdict(self._read_settings_locked())
            for key in EBikeSettings().__dict__.keys():
                if key in updates and updates[key] is not None:
                    current[key] = updates[key]
            settings = EBikeSettings(**current).normalized()
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.config_path.parent,
                prefix=".ebike-",
                suffix=".tmp",
                delete=False,
            ) as fh:
                json.dump(asdict(settings), fh, ensure_ascii=False, indent=2)
                tmp_name = fh.name
            os.replace(tmp_name, self.config_path)
            self.detector.update_settings(settings)
            return settings

    def process_detections(
        self,
        elevator_id: str,
        detections: list[dict[str, Any]],
        *,
        elevator_name: str = "",
        now: float | None = None,
        relay_post: Callable[..., Any] | None = None,
    ) -> dict[str, Any]:
        result = self.detector.evaluate_detections(elevator_id, detections, now=now)
        cfg = result.pop("_settings_snapshot", None) or self.detector.settings
        relay_status = "not_configured"
        if result.get("triggered"):
            if cfg.relay_webhook_url:
                payload = {
                    "event": "ebike_door_hold",
                    "elevator_id": elevator_id,
                    "elevator_name": elevator_name or elevator_id,
                    "hold_seconds": cfg.relay_hold_seconds,
                    "detections": result.get("detections", []),
                }
                poster = relay_post or (lambda url, json: httpx.post(url, json=json, timeout=3.0))
                try:
                    resp = poster(cfg.relay_webhook_url, json=payload)
                    code = getattr(resp, "status_code", 200)
                    relay_status = "triggered" if int(code) < 400 else f"http_{code}"
                except Exception as exc:
                    relay_status = f"error:{exc}"

            event_record = {
                "elevator_id": elevator_id,
                "elevator_name": elevator_name or elevator_id,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "detections": result.get("detections", []),
                "voice_deterrence": result.get("voice_deterrence", False),
                "relay_status": relay_status,
            }
            with self._lock:
                self._recent_events.appendleft(event_record)

        result["relay_status"] = relay_status
        return result

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            events = list(self._recent_events)
        return {
            "settings": asdict(self.get_settings()),
            "recent_events": events,
        }
