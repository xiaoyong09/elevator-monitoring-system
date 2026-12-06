from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import threading
import uuid
from typing import Any

import cv2
import numpy as np


class ReplayEvaluationService:
    """Single-worker, read-only analysis of already captured event footage."""

    _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="replay-evaluation")
    _lock = threading.Lock()
    _tasks: dict[str, dict[str, Any]] = {}

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.output_root = self.root / "replay-results"
        self.output_root.mkdir(parents=True, exist_ok=True)

    def submit(self, *, elevator, manifest_name: str, samples: list[dict[str, Any]]) -> dict[str, Any]:
        task_id = f"replay-{uuid.uuid4().hex[:12]}"
        task = {
            "task_id": task_id,
            "status": "queued",
            "elevator_id": elevator.id,
            "manifest_name": manifest_name,
            "created_at": datetime.now().isoformat(),
            "result": None,
            "error": "",
        }
        with self._lock:
            self._tasks[task_id] = task
        self._executor.submit(self._run, task_id, elevator.config.to_dict(), samples)
        return dict(task)

    def get(self, task_id: str) -> dict[str, Any] | None:
        with self._lock:
            task = self._tasks.get(task_id)
            return dict(task) if task else None

    def _run(self, task_id: str, config: dict[str, Any], samples: list[dict[str, Any]]) -> None:
        self._update(task_id, status="running")
        try:
            relevant = [item for item in samples if str(item.get("elevator_id") or "") == self._task_elevator(task_id)]
            labelled = [item for item in relevant if item.get("expected") in {True, False}]
            media = [self._analyze_media(item.get("source") or "") for item in relevant]
            media = [item for item in media if item is not None]
            false_positives = [item for item in labelled if item.get("expected") is False and item.get("predicted") is True]
            candidates = self._candidate_configs(config, false_positives)
            result = {
                "completed_at": datetime.now().isoformat(),
                "sample_count": len(labelled),
                "media_count": len(media),
                "metrics": {
                    "false_positives": len(false_positives),
                    "false_positive_rate": round(len(false_positives) / len(labelled), 4) if labelled else None,
                },
                "media_summary": self._media_summary(media),
                "candidates": candidates,
                "recommendation": candidates[0] if candidates else {"config": config, "reason": "insufficient_labelled_samples"},
            }
            path = self.output_root / f"{task_id}.json"
            path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            self._update(task_id, status="completed", result=result)
        except Exception as exc:
            self._update(task_id, status="failed", error=str(exc))

    def _task_elevator(self, task_id: str) -> str:
        with self._lock:
            return str(self._tasks[task_id]["elevator_id"])

    def _update(self, task_id: str, **changes: Any) -> None:
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id].update(changes)

    def _analyze_media(self, source: str) -> dict[str, Any] | None:
        path = self._resolve_source(source)
        if path is None or path.suffix.lower() not in {".mp4", ".avi", ".mov", ".mkv"}:
            return None
        capture = cv2.VideoCapture(str(path))
        if not capture.isOpened():
            return None
        means = []
        previous = None
        changes = []
        try:
            while len(means) < 120:
                ok, frame = capture.read()
                if not ok or frame is None:
                    break
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                means.append(float(np.mean(gray)))
                if previous is not None:
                    changes.append(float(np.mean(cv2.absdiff(previous, gray)) / 255.0))
                previous = gray
        finally:
            capture.release()
        if not means:
            return None
        return {
            "source": source,
            "frames": len(means),
            "mean_luma": round(float(np.mean(means)), 3),
            "luma_std": round(float(np.std(means)), 3),
            "mean_change": round(float(np.mean(changes)), 5) if changes else 0.0,
        }

    def _resolve_source(self, source: str) -> Path | None:
        text = str(source or "").strip().replace("\\", "/")
        if not text or "://" in text:
            return None
        path = Path(text)
        if path.is_absolute():
            return None
        candidate = (self.root.parent.parent / path).resolve()
        try:
            candidate.relative_to(self.root.parent.parent)
        except ValueError:
            return None
        return candidate if candidate.exists() else None

    def _candidate_configs(self, config: dict[str, Any], false_positives: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if len(false_positives) < 3:
            return []
        candidate = dict(config)
        types = {str(item.get("alarm_type") or "") for item in false_positives}
        reasons = []
        if "trap" in types:
            candidate["suspect_threshold"] = min(600, int(round(float(config.get("suspect_threshold", 90)) * 1.1)))
            reasons.append("trap_false_positive_samples")
        if "door_block" in types:
            candidate["door_block_time"] = min(600, int(round(float(config.get("door_block_time", 60)) * 1.1)))
            reasons.append("door_block_false_positive_samples")
        return [{"config": candidate, "reason": ",".join(reasons), "auto_apply": False}]

    def _media_summary(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        if not items:
            return {"available": False}
        return {
            "available": True,
            "mean_luma": round(float(np.mean([item["mean_luma"] for item in items])), 3),
            "mean_change": round(float(np.mean([item["mean_change"] for item in items])), 5),
        }
