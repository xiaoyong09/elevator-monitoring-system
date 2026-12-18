from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import os
import queue
import threading
import time
import weakref
from typing import Any, Optional

import cv2
import numpy as np

from .roi_manager import ROI
from ..utils.opencv_compat import load_onnx_net, normalize_dnn_engine
from .evidence_consensus import ai_observation_time
from .onnx_runtime_backend import PersonSession, RUNTIME_PROVIDERS, detect_accelerator_capabilities
from .person_count_review import PersonCountReview


COCO_LABELS = [
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
    "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat",
    "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
    "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
    "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
    "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
    "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake",
    "chair", "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop",
    "mouse", "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
]


@dataclass
class AIVisionConfig:
    enabled: bool = False
    backend: str = "opencv_dnn_onnx"
    model_path: str = ""
    input_size: int = 640
    confidence_threshold: float = 0.35
    nms_threshold: float = 0.45
    min_interval_seconds: float = 1.0
    trigger_mode: str = "always"
    max_detections: int = 20
    person_class_ids: tuple[int, ...] = (0,)
    person_confirm_threshold: float = 0.55
    labels: list[str] = field(default_factory=lambda: list(COCO_LABELS))
    dnn_engine: str = "auto"
    result_max_age_seconds: float = 3.0
    runtime: str = ""
    pool_size: int = 0

    def __post_init__(self):
        self.dnn_engine = normalize_dnn_engine(self.dnn_engine)
        self.runtime = str(self.runtime or "").strip().lower()
        try:
            self.pool_size = max(0, min(16, int(self.pool_size or 0)))
        except (TypeError, ValueError):
            self.pool_size = 0


_pool_lock = threading.Lock()
_model_pools = weakref.WeakValueDictionary()


class _ModelPool:
    """FIFO leases keep busy streams from repeatedly overtaking waiting streams."""

    def __init__(self, size, runtime="opencv"):
        self.maxsize = size
        self.runtime = runtime
        self.fallback_reason = ""
        self._available = deque([None] * size)
        self._waiters = deque()
        self._condition = threading.Condition()

    def acquire(self, deadline, cancelled):
        ticket = object()
        with self._condition:
            self._waiters.append(ticket)
            try:
                while not cancelled():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise queue.Empty
                    if self._waiters[0] is ticket and self._available:
                        return self._available.popleft()
                    self._condition.wait(min(.1, remaining))
                raise queue.Empty
            finally:
                self._waiters.remove(ticket)
                if self._available:
                    self._condition.notify_all()

    def release(self, net):
        with self._condition:
            self._available.append(net)
            self._condition.notify_all()


_HARDWARE_RUNTIMES = {"directml", "cuda", "openvino"}


def _auto_select_runtime() -> str:
    caps = detect_accelerator_capabilities()
    if not caps.get("onnxruntime_installed"):
        return "opencv"
    providers = set(caps.get("available_providers") or [])
    if "CUDAExecutionProvider" in providers:
        return "cuda"
    if "DmlExecutionProvider" in providers:
        return "directml"
    if "OpenVINOExecutionProvider" in providers:
        return "openvino"
    return "opencv"


def resolve_ai_runtime_and_pool(config: Optional[AIVisionConfig] = None) -> tuple[str, int]:
    """Resolve effective inference runtime and shared pool size (env overrides config)."""
    env_runtime = os.environ.get("ELEVATOR_AI_RUNTIME", "").strip().lower()
    cfg_runtime = str(getattr(config, "runtime", "") or "").strip().lower() if config is not None else ""
    runtime = env_runtime or cfg_runtime or "opencv"
    if runtime == "auto":
        runtime = _auto_select_runtime()

    env_pool_raw = os.environ.get("ELEVATOR_AI_POOL_SIZE", "").strip()
    if env_pool_raw:
        slots = int(env_pool_raw) if env_pool_raw in {str(n) for n in range(1, 17)} else 0
    elif config is not None and int(getattr(config, "pool_size", 0) or 0) > 0:
        slots = max(1, min(16, int(config.pool_size)))
    elif runtime in _HARDWARE_RUNTIMES:
        # Hardware providers (especially DirectML) perform best sharing 1 GPU session across streams.
        slots = 1
    else:
        slots = 0

    return runtime, slots


def model_pool_size(config: Optional[AIVisionConfig] = None) -> int:
    if config is not None:
        _, slots = resolve_ai_runtime_and_pool(config)
        return slots
    raw = os.environ.get("ELEVATOR_AI_POOL_SIZE", "0").strip()
    return int(raw) if raw in {str(n) for n in range(1, 17)} else 0


def configure_monitor_threads(pool_size_override: Optional[int] = None) -> int:
    """Call at process startup only. OpenCV's thread setting is process-wide."""
    slots = model_pool_size()
    if not slots and pool_size_override is not None:
        try:
            slots = max(0, min(16, int(pool_size_override)))
        except (TypeError, ValueError):
            slots = 0
    if slots:
        cv2.setNumThreads(1)
    return slots


def _shared_models(config):
    """Workers exclusively lease one network for both views."""
    runtime, slots = resolve_ai_runtime_and_pool(config)
    if not slots or not config.enabled or config.backend != "opencv_dnn_onnx":
        return None
    path = os.path.normcase(os.path.realpath(config.model_path))
    try:
        stat = os.stat(path)
    except OSError:
        return None
    key = (path, stat.st_size, stat.st_mtime_ns, config.dnn_engine, config.input_size, slots, runtime)
    with _pool_lock:
        pool = _model_pools.get(key)
        if pool is None:
            pool = _ModelPool(slots, runtime)
            if runtime != "opencv" and runtime not in RUNTIME_PROVIDERS:
                pool.fallback_reason = "unknown_runtime"
            _model_pools[key] = pool
        return pool


class AIVisionDetector:
    """Optional low-frequency async AI detector for cabin occupancy review."""

    def __init__(self, config: Optional[AIVisionConfig] = None, model_factory: Optional[Any] = None):
        self.config = config or AIVisionConfig()
        self._model_factory = model_factory
        self._pool = _shared_models(self.config) if model_factory is None else None
        self._pool_wait_ms = 0.0
        self._expired_jobs = 0
        self._replaced_jobs = 0
        self._active_runtime = "unloaded"
        self._submitted_jobs = 0
        self._completed_jobs = 0
        self._net = None
        self._load_error = ""
        self._last_submit_at = 0.0
        self._latest_result = self._status_result("not_started")
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue(maxsize=1)
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._tracks: dict[int, dict[str, Any]] = {}
        self._next_track_id = 1
        self._generation = 0
        self._count_review = PersonCountReview()

    def close(self):
        self._stop_event.set()
        with self._lock:
            self._generation += 1
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=1.5)
        self._worker = None

    def reset(self):
        with self._lock:
            self._generation += 1
            self._latest_result = self._status_result("reset")
            self._tracks = {}
            self._next_track_id = 1
            self._count_review.reset()
        self._last_submit_at = 0.0
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def get_latest_result(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._latest_result)

    def get_status(self) -> dict[str, Any]:
        result = self.get_latest_result()
        fresh = ai_observation_time(result, self.config.result_max_age_seconds) is not None
        status = result.get("status", "unknown")
        if not self.config.enabled:
            status = "disabled"
        elif not self.config.model_path:
            status = "unconfigured"
        elif not os.path.isfile(self.config.model_path):
            status = "model_missing"
        elif status == "inferred" and not fresh:
            status = "expired"
        return {
            "enabled": bool(self.config.enabled),
            "backend": self.config.backend,
            "dnn_engine": self.config.dnn_engine,
            "model_path_configured": bool(self.config.model_path),
            "status": status,
            "state": result.get("state", "unknown") if status == "inferred" else "unknown",
            "person_detection_available": status == "inferred" and fresh,
            "source": "ai_model",
            "trigger_mode": self.config.trigger_mode,
            "reason": result.get("reason", ""),
            "last_inference_ms": result.get("inference_ms"),
            "model_pool_size": self._pool.maxsize if self._pool is not None else 0,
            "runtime_requested": self._pool.runtime if self._pool else self.config.backend,
            "runtime_active": self._active_runtime,
            "runtime_fallback": self._pool.fallback_reason if self._pool else "",
            "submitted_jobs": self._submitted_jobs,
            "completed_jobs": self._completed_jobs,
            "last_pool_wait_ms": self._pool_wait_ms,
            "expired_pool_jobs": self._expired_jobs,
            "replaced_pending_jobs": self._replaced_jobs,
            "last_updated_at": result.get("updated_at"),
            'person_count': result.get('person_count', 0) if fresh else None,
            'confirmed_person_count': result.get('confirmed_person_count', 0) if fresh else None,
            'reviewed_person_count': result.get('reviewed_person_count') if fresh else None,
            'count_candidate': result.get('count_candidate') if fresh else None,
            'count_review_pending': bool(result.get('count_review_pending', True)) if fresh else True,
            'accelerators': detect_accelerator_capabilities(),
        }

    def update(
        self,
        frame: np.ndarray,
        detection_roi: Optional[ROI],
        *,
        mask: Optional[np.ndarray] = None,
        candidate_state: str = "none",
        force: bool = False,
    ) -> dict[str, Any]:
        if not self.config.enabled:
            return self._status_result("disabled")
        if not self.config.model_path:
            return self._status_result("unconfigured", reason="model_path_empty")
        if detection_roi is None:
            return self._status_result("skipped", reason="detection_roi_missing")
        if frame is None or frame.size == 0:
            return self._status_result("skipped", reason="frame_empty")
        if not os.path.isfile(self.config.model_path):
            return self._status_result("model_missing", reason="model_path_not_found")

        # Validate even between submissions so a masked ROI clears stale tracks.
        region = self._roi_view(frame, detection_roi, mask)
        if region is None:
            self.reset()
            return self._status_result("skipped", reason="detection_roi_invalid_or_masked")

        self._ensure_worker()
        now = time.monotonic()
        submitted = False
        if force or self._should_submit(now, candidate_state):
            crop = self._snapshot_roi(*region)
            self._put_latest_job({"crop": crop, "submitted_at": time.time(), "queued_at": now,
                                  "roi": self._roi_payload(detection_roi), "generation": self._generation})
            self._last_submit_at = now
            self._submitted_jobs += 1
            submitted = True

        latest = self.get_latest_result()
        latest.update(
            {
                "enabled": True,
                "backend": self.config.backend,
                "submitted": submitted,
                "trigger_mode": self.config.trigger_mode,
            }
        )
        return latest

    def _ensure_worker(self):
        if self._worker and self._worker.is_alive():
            return
        self._stop_event.clear()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def _worker_loop(self):
        while not self._stop_event.is_set():
            try:
                job = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            started = time.perf_counter()
            try:
                if self._pool is None:
                    detections = self._infer(job["crop"])
                else:
                    detections = self._infer_pooled(job)
                    if detections is None:
                        continue
                inference_ms = round((time.perf_counter() - started) * 1000, 2)
                with self._lock:
                    if job.get("generation") != self._generation:
                        continue
                    crop_shape = job["crop"].shape[:2] if job.get("crop") is not None else None
                    detections = self._apply_lightweight_tracking(
                        detections,
                        now=time.time(),
                        roi_shape=crop_shape,
                    )
                    self._latest_result = self._build_detection_result(
                        detections, inference_ms=inference_ms,
                        submitted_at=job.get("submitted_at"), roi=job.get("roi"),
                    )
                    self._completed_jobs += 1
            except Exception as exc:
                with self._lock:
                    if job.get("generation") == self._generation:
                        self._latest_result = self._status_result("inference_error", reason=str(exc))

    def _prepare_net(self, net):
        pool = self._pool
        if pool and pool.runtime != "opencv" and not pool.fallback_reason:
            if net is not None:
                return net
            try:
                return PersonSession(self.config.model_path, self.config.input_size, pool.runtime)
            except Exception as exc:
                pool.fallback_reason = "load:" + type(exc).__name__
        if net is None or isinstance(net, PersonSession):
            with _pool_lock:
                return load_onnx_net(self.config.model_path, engine=self.config.dnn_engine)
        return net

    def _run_views(self, crop, net):
        try:
            detections = self._infer_with_net(crop, net)
        except Exception as exc:
            if not isinstance(net, PersonSession):
                raise
            self._pool.fallback_reason = "inference:" + type(exc).__name__
            net = self._prepare_net(None)
            detections = self._infer_with_net(crop, net)
        self._active_runtime = net.runtime if isinstance(net, PersonSession) else "opencv"
        return net, detections

    def warmup_pool(self):
        """Only before starting capture. Never publish synthetic observations."""
        if not self._pool or self._pool.runtime == "opencv":
            return
        for _ in range(self._pool.maxsize):
            net = self._pool.acquire(time.monotonic() + 5, lambda: False)
            try:
                net = self._prepare_net(net)
                net, _ = self._run_views(np.zeros((128, 128, 3), np.uint8), net)
            except Exception:
                net = None
                raise
            finally:
                self._pool.release(net)

    def _infer_pooled(self, job):
        started = time.perf_counter()
        deadline = job["queued_at"] + self.config.result_max_age_seconds

        def cancelled():
            return self._stop_event.is_set() or job["generation"] != self._generation

        try:
            net = self._pool.acquire(deadline, cancelled)
        except queue.Empty:
            if not cancelled():
                self._expired_jobs += 1
            return None
        finally:
            self._pool_wait_ms = round((time.perf_counter() - started) * 1000, 2)
        try:
            if cancelled():
                return None
            net = self._prepare_net(net)
            if cancelled():
                return None
            if time.monotonic() >= deadline:
                self._expired_jobs += 1
                return None
            net, detections = self._run_views(job["crop"], net)
            if time.monotonic() >= deadline:
                self._expired_jobs += 1
                return None
            return detections
        except Exception:
            net = None
            raise
        finally:
            self._pool.release(net)

    def _should_submit(self, now: float, candidate_state: str) -> bool:
        interval = max(0.1, float(self.config.min_interval_seconds or 1.0))
        if now - self._last_submit_at < interval:
            return False
        mode = str(self.config.trigger_mode or "candidate").strip().lower()
        if mode == "always":
            return True
        return str(candidate_state or "").strip().lower() in {"person", "uncertain"}

    def _put_latest_job(self, job: dict[str, Any]):
        while True:
            try:
                self._queue.get_nowait()
                self._replaced_jobs += 1
            except queue.Empty:
                break
        try:
            self._queue.put_nowait(job)
        except queue.Full:
            pass

    def _load_model(self):
        if self._net is not None:
            return self._net
        backend = str(self.config.backend or "").strip().lower()
        if backend == "opencv_dnn_onnx":
            self._net = load_onnx_net(self.config.model_path, engine=self.config.dnn_engine)
            return self._net
        if backend == "ultralytics_yolo":
            if self._model_factory is not None:
                self._net = self._model_factory(self.config.model_path)
                return self._net
            try:
                from ultralytics import YOLO
            except Exception as exc:
                raise RuntimeError("ultralytics_unavailable") from exc
            self._net = YOLO(self.config.model_path)
            return self._net
        raise RuntimeError(f"unsupported_backend:{self.config.backend}")
        return self._net

    def _infer(self, crop: np.ndarray) -> list[dict[str, Any]]:
        if self._pool and self._pool.runtime != "opencv":
            self._net, result = self._run_views(crop, self._prepare_net(self._net))
            return result
        self._active_runtime = "opencv" if self.config.backend == "opencv_dnn_onnx" else self.config.backend
        return self._infer_with_net(crop, self._load_model())

    def _infer_with_net(self, crop: np.ndarray, net) -> list[dict[str, Any]]:
        size = max(96, int(self.config.input_size or 640))
        backend = str(self.config.backend or "").strip().lower()
        if backend == "ultralytics_yolo":
            results = net(
                crop,
                imgsz=size,
                conf=float(self.config.confidence_threshold),
                verbose=False,
            )
            return self._parse_ultralytics_results(results, crop_shape=crop.shape[:2])

        # YOLO was trained with aspect-preserving letterbox images. Stretching
        # a 352x288 camera image (or a tall cabin ROI) into a square changes
        # human shape and disproportionately hurts crouching/low occupants.
        detections = self._infer_letterbox_view(net, crop, size)
        height, width = crop.shape[:2]
        if min(height, width) >= 96:
            # A second, overlapping lower-cabin view keeps low occupants at a
            # useful scale. Only person detections supplement the main view.
            offset_y = int(height * 0.35)
            for item in self._infer_letterbox_view(net, crop[offset_y:], size):
                if item["class_id"] in self.config.person_class_ids:
                    item["box"]["y"] += offset_y
                    detections.append(item)
        return self._suppress_duplicates(detections)

    def _infer_letterbox_view(self, net, image: np.ndarray, size: int) -> list[dict[str, Any]]:
        height, width = image.shape[:2]
        scale = min(size / width, size / height)
        scaled_w, scaled_h = max(1, round(width * scale)), max(1, round(height * scale))
        pad_x, pad_y = (size - scaled_w) // 2, (size - scaled_h) // 2
        canvas = np.full((size, size, 3), 114, dtype=np.uint8)
        canvas[pad_y:pad_y + scaled_h, pad_x:pad_x + scaled_w] = cv2.resize(image, (scaled_w, scaled_h))
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 255.0, (size, size), swapRB=True, crop=False)
        if isinstance(net, PersonSession):
            output = net.forward_blob(blob)
        else:
            net.setInput(blob)
            output = net.forward()
        parsed = self._parse_yolo_output(output, crop_shape=(size, size), input_size=size)
        restored = []
        for item in parsed:
            box = item["box"]
            left = max(0, (box["x"] - pad_x) / (scaled_w / width))
            top = max(0, (box["y"] - pad_y) / (scaled_h / height))
            right = min(width, (box["x"] + box["width"] - pad_x) / (scaled_w / width))
            bottom = min(height, (box["y"] + box["height"] - pad_y) / (scaled_h / height))
            if right <= left or bottom <= top:
                continue
            item["box"] = {"x": int(left), "y": int(top),
                           "width": max(1, int(right - left)), "height": max(1, int(bottom - top))}
            restored.append(item)
        return restored

    def _suppress_duplicates(self, detections: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # Suppress within each class so an overlapping object cannot erase a
        # person. Merge the two views before tracking/counting, never add counts.
        selected = []
        for class_id in sorted({item["class_id"] for item in detections}):
            group = [item for item in detections if item["class_id"] == class_id]
            boxes = [[item["box"][k] for k in ("x", "y", "width", "height")] for item in group]
            indexes = cv2.dnn.NMSBoxes(boxes, [float(item["confidence"]) for item in group],
                                       float(self.config.confidence_threshold), float(self.config.nms_threshold))
            selected.extend(group[int(index)] for index in np.asarray(indexes).reshape(-1))
        return sorted(selected, key=lambda item: item["confidence"], reverse=True)[:max(1, self.config.max_detections)]

    def _parse_ultralytics_results(
        self,
        results: Any,
        *,
        crop_shape: tuple[int, int],
    ) -> list[dict[str, Any]]:
        if results is None:
            return []
        first = results[0] if isinstance(results, (tuple, list)) and results else results
        boxes = getattr(first, "boxes", None)
        if boxes is None:
            return []

        xyxy = self._as_numpy(getattr(boxes, "xyxy", []))
        confidences = self._as_numpy(getattr(boxes, "conf", []))
        class_ids = self._as_numpy(getattr(boxes, "cls", []))
        if xyxy.size == 0:
            return []
        xyxy = np.asarray(xyxy, dtype=np.float32).reshape(-1, 4)
        confidences = np.asarray(confidences, dtype=np.float32).reshape(-1)
        class_ids = np.asarray(class_ids, dtype=np.float32).reshape(-1)

        crop_h, crop_w = crop_shape
        detections = []
        for index, coords in enumerate(xyxy):
            confidence = float(confidences[index]) if index < len(confidences) else 0.0
            if confidence < float(self.config.confidence_threshold):
                continue
            class_id = int(class_ids[index]) if index < len(class_ids) else -1
            x1, y1, x2, y2 = [float(value) for value in coords]
            left = max(0, min(crop_w - 1, int(round(x1))))
            top = max(0, min(crop_h - 1, int(round(y1))))
            right = max(left + 1, min(crop_w, int(round(x2))))
            bottom = max(top + 1, min(crop_h, int(round(y2))))
            detections.append(
                {
                    "class_id": class_id,
                    "label": self._label_for(class_id),
                    "confidence": round(confidence, 4),
                    "box": {
                        "x": int(left),
                        "y": int(top),
                        "width": int(right - left),
                        "height": int(bottom - top),
                    },
                }
            )
        return detections[: max(1, int(self.config.max_detections or 20))]

    def _apply_lightweight_tracking(
        self,
        detections: list[dict[str, Any]],
        *,
        now: Optional[float] = None,
        roi_shape: Optional[tuple[int, int]] = None,
    ) -> list[dict[str, Any]]:
        timestamp = float(time.time() if now is None else now)
        matched_track_ids: set[int] = set()
        results: dict[int, dict[str, Any]] = {}

        high_indices: list[int] = []
        low_indices: list[int] = []
        for idx, detection in enumerate(detections):
            if self._is_high_score_detection(detection):
                high_indices.append(idx)
            else:
                low_indices.append(idx)

        # Stage 1: match high-confidence detections against all active tracks.
        stage1_matches, unmatched_high = self._greedy_match_tracks(
            detections,
            high_indices,
            candidate_track_ids=list(self._tracks.keys()),
            timestamp=timestamp,
            roi_shape=roi_shape,
            stage=1,
        )
        for idx, track_id in stage1_matches:
            matched_track_ids.add(track_id)
            results[idx] = self._update_matched_track(
                track_id, detections[idx], timestamp=timestamp, recovered_by_low_score=False
            )

        # Stage 2: recover briefly occluded / crouching tracks via lower-score boxes.
        remaining_tracks = [tid for tid in self._tracks.keys() if tid not in matched_track_ids]
        stage2_matches, unmatched_low = self._greedy_match_tracks(
            detections,
            low_indices,
            candidate_track_ids=remaining_tracks,
            timestamp=timestamp,
            roi_shape=roi_shape,
            stage=2,
        )
        for idx, track_id in stage2_matches:
            matched_track_ids.add(track_id)
            results[idx] = self._update_matched_track(
                track_id, detections[idx], timestamp=timestamp, recovered_by_low_score=True
            )

        # Unmatched high-score detections start tentative tracks; isolated low-score
        # noise never initiates or confirms a phantom track on its own.
        for idx in unmatched_high:
            detection = detections[idx]
            box = dict(detection.get("box") or {})
            center = self._box_center(box)
            class_id = int(detection.get("class_id", -1))
            track_id = self._next_track_id
            self._next_track_id += 1
            self._tracks[track_id] = {
                "class_id": class_id,
                "box": box,
                "center": center,
                "previous_center": center,
                "velocity": (0.0, 0.0),
                "first_seen": timestamp,
                "last_seen": timestamp,
                "hits": 1,
                "speed": 0.0,
            }
            matched_track_ids.add(track_id)
            item = dict(detection)
            item["track_id"] = track_id
            item["dwell_seconds"] = 0.0
            item["track_hits"] = 1
            item["track_confirmed"] = False
            item["track_speed"] = 0.0
            item["recovered_by_low_score"] = False
            results[idx] = item

        for idx in unmatched_low:
            item = dict(detections[idx])
            item["track_id"] = None
            item["dwell_seconds"] = 0.0
            item["track_hits"] = 0
            item["track_confirmed"] = False
            item["track_speed"] = 0.0
            item["recovered_by_low_score"] = False
            results[idx] = item

        self._prune_tracks(timestamp, keep_ids=matched_track_ids)
        return [results[idx] for idx in range(len(detections))]

    def _is_high_score_detection(self, detection: dict[str, Any]) -> bool:
        class_id = int(detection.get("class_id", -1))
        confidence = float(detection.get("confidence", 0.0) or 0.0)
        if class_id in set(self.config.person_class_ids):
            return confidence >= float(self.config.person_confirm_threshold)
        return confidence >= max(float(self.config.confidence_threshold), 0.50)

    def _greedy_match_tracks(
        self,
        detections: list[dict[str, Any]],
        det_indices: list[int],
        *,
        candidate_track_ids: list[int],
        timestamp: float,
        roi_shape: Optional[tuple[int, int]],
        stage: int,
    ) -> tuple[list[tuple[int, int]], list[int]]:
        if not det_indices or not candidate_track_ids:
            return [], list(det_indices)

        scored_pairs: list[tuple[float, int, int]] = []
        for idx in det_indices:
            detection = detections[idx]
            det_box = detection.get("box") or {}
            class_id = int(detection.get("class_id", -1))
            for track_id in candidate_track_ids:
                track = self._tracks.get(track_id)
                if not track or int(track.get("class_id", -1)) != class_id:
                    continue
                elapsed = max(0.0, timestamp - float(track.get("last_seen", timestamp) or timestamp))
                score = self._match_pair_score(det_box, track, elapsed, roi_shape=roi_shape, stage=stage)
                if score is not None:
                    scored_pairs.append((score, idx, track_id))

        scored_pairs.sort(key=lambda entry: entry[0], reverse=True)
        used_dets: set[int] = set()
        used_tracks: set[int] = set()
        matches: list[tuple[int, int]] = []
        for _, idx, track_id in scored_pairs:
            if idx in used_dets or track_id in used_tracks:
                continue
            used_dets.add(idx)
            used_tracks.add(track_id)
            matches.append((idx, track_id))

        unmatched = [idx for idx in det_indices if idx not in used_dets]
        return matches, unmatched

    def _match_pair_score(
        self,
        det_box: dict[str, Any],
        track: dict[str, Any],
        elapsed: float,
        *,
        roi_shape: Optional[tuple[int, int]],
        stage: int,
    ) -> Optional[float]:
        track_box = track.get("box") or {}
        pred_box = self._predict_box(track, elapsed)
        iou = max(self._box_iou(det_box, track_box), self._box_iou(det_box, pred_box))

        det_center = self._box_center(det_box)
        track_center = track.get("center", det_center)
        pred_center = self._box_center(pred_box) if pred_box else track_center
        min_dist = min(self._distance(det_center, track_center), self._distance(det_center, pred_center))

        det_w = float(det_box.get("width", 0.0) or 0.0)
        det_h = float(det_box.get("height", 0.0) or 0.0)
        trk_w = float(track_box.get("width", 0.0) or 0.0)
        trk_h = float(track_box.get("height", 0.0) or 0.0)
        if roi_shape and len(roi_shape) >= 2 and roi_shape[0] > 0 and roi_shape[1] > 0:
            diag = max(100.0, math.hypot(float(roi_shape[1]), float(roi_shape[0])))
        else:
            diag = max(120.0, math.hypot(max(det_w, trk_w), max(det_h, trk_h)) * 2.5)
        norm_dist = min_dist / diag

        max_box_span = max(det_w, det_h, trk_w, trk_h, 32.0)
        if stage == 1:
            valid = bool(iou >= 0.15 or (norm_dist <= 0.18 and min_dist <= max(40.0, 1.25 * max_box_span)))
        else:
            valid = bool(iou >= 0.20 or norm_dist <= 0.12)
        if not valid:
            return None
        return round(iou * 0.7 + max(0.0, 1.0 - norm_dist / 0.25) * 0.3, 6)

    def _update_matched_track(
        self,
        track_id: int,
        detection: dict[str, Any],
        *,
        timestamp: float,
        recovered_by_low_score: bool,
    ) -> dict[str, Any]:
        track = self._tracks[track_id]
        box = dict(detection.get("box") or {})
        center = self._box_center(box)
        previous_center = track.get("center", center)
        previous_seen = float(track.get("last_seen", timestamp) or timestamp)
        elapsed = max(0.001, timestamp - previous_seen)
        vx = (center[0] - previous_center[0]) / elapsed
        vy = (center[1] - previous_center[1]) / elapsed
        speed = round(self._distance(center, previous_center) / elapsed, 2)

        track["box"] = box
        track["center"] = center
        track["previous_center"] = previous_center
        track["velocity"] = (vx, vy)
        track["last_seen"] = timestamp
        track["hits"] = int(track.get("hits", 0) or 0) + 1
        track["speed"] = speed

        first_seen = float(track.get("first_seen", timestamp) or timestamp)
        item = dict(detection)
        item["track_id"] = track_id
        item["dwell_seconds"] = round(max(0.0, timestamp - first_seen), 2)
        item["track_hits"] = int(track["hits"])
        item["track_confirmed"] = bool(track["hits"] >= 2)
        item["track_speed"] = float(speed)
        item["recovered_by_low_score"] = recovered_by_low_score
        return item

    def _predict_box(self, track: dict[str, Any], elapsed: float) -> dict[str, Any]:
        box = track.get("box") or {}
        if not box:
            return {}
        dt = min(1.5, max(0.0, float(elapsed or 0.0)))
        vx, vy = track.get("velocity") or (0.0, 0.0)
        return {
            "x": float(box.get("x", 0.0) or 0.0) + float(vx) * dt,
            "y": float(box.get("y", 0.0) or 0.0) + float(vy) * dt,
            "width": float(box.get("width", 0.0) or 0.0),
            "height": float(box.get("height", 0.0) or 0.0),
        }

    def _box_iou(self, box_a: dict[str, Any], box_b: dict[str, Any]) -> float:
        ax1 = float(box_a.get("x", 0.0) or 0.0)
        ay1 = float(box_a.get("y", 0.0) or 0.0)
        aw = max(0.0, float(box_a.get("width", 0.0) or 0.0))
        ah = max(0.0, float(box_a.get("height", 0.0) or 0.0))
        bx1 = float(box_b.get("x", 0.0) or 0.0)
        by1 = float(box_b.get("y", 0.0) or 0.0)
        bw = max(0.0, float(box_b.get("width", 0.0) or 0.0))
        bh = max(0.0, float(box_b.get("height", 0.0) or 0.0))
        if aw <= 0.0 or ah <= 0.0 or bw <= 0.0 or bh <= 0.0:
            return 0.0
        inter_x1 = max(ax1, bx1)
        inter_y1 = max(ay1, by1)
        inter_x2 = min(ax1 + aw, bx1 + bw)
        inter_y2 = min(ay1 + ah, by1 + bh)
        if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
            return 0.0
        inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
        union_area = aw * ah + bw * bh - inter_area
        return float(inter_area / max(union_area, 1e-6))

    def _match_track(
        self,
        class_id: int,
        center: tuple[float, float],
        matched_track_ids: set[int],
    ) -> Optional[int]:
        best_id = None
        best_distance = float("inf")
        for track_id, track in self._tracks.items():
            if track_id in matched_track_ids:
                continue
            if int(track.get("class_id", -1)) != class_id:
                continue
            distance = self._distance(center, track.get("center", center))
            if distance < best_distance:
                best_distance = distance
                best_id = track_id
        return best_id if best_distance <= 40.0 else None

    def _prune_tracks(self, now: float, *, keep_ids: set[int]):
        stale_ids = [
            track_id
            for track_id, track in self._tracks.items()
            if track_id not in keep_ids and now - float(track.get("last_seen", now) or now) > 5.0
        ]
        for track_id in stale_ids:
            self._tracks.pop(track_id, None)

    def _box_center(self, box: dict[str, Any]) -> tuple[float, float]:
        x = float(box.get("x", 0.0) or 0.0)
        y = float(box.get("y", 0.0) or 0.0)
        width = float(box.get("width", 0.0) or 0.0)
        height = float(box.get("height", 0.0) or 0.0)
        return (x + width / 2.0, y + height / 2.0)

    def _distance(self, first: tuple[float, float], second: Any) -> float:
        sx, sy = second if isinstance(second, tuple) and len(second) == 2 else first
        return float(((first[0] - sx) ** 2 + (first[1] - sy) ** 2) ** 0.5)

    def _as_numpy(self, value: Any) -> np.ndarray:
        if hasattr(value, "detach"):
            value = value.detach()
        if hasattr(value, "cpu"):
            value = value.cpu()
        if hasattr(value, "numpy"):
            value = value.numpy()
        return np.asarray(value)

    def _parse_yolo_output(self, output: Any, *, crop_shape: tuple[int, int], input_size: int) -> list[dict[str, Any]]:
        predictions = self._normalize_output(output)
        boxes: list[list[int]] = []
        confidences: list[float] = []
        class_ids: list[int] = []
        crop_h, crop_w = crop_shape
        scale_x = float(crop_w) / float(input_size)
        scale_y = float(crop_h) / float(input_size)

        if predictions.shape[1] < 6:
            return []
        # Reject low scores in bulk. Keep the scalar box conversion and NMS
        # order. Match Python float arithmetic even at the threshold.
        with_objectness = predictions.shape[1] >= 85
        scores = predictions[:, 5 if with_objectness else 4:]
        confidence_max = scores.max(axis=1).astype(np.float64)
        if with_objectness:
            confidence_max *= predictions[:, 4]
        for index in np.flatnonzero(~(confidence_max < float(self.config.confidence_threshold))):
            row = predictions[index]

            x, y, width, height = [float(v) for v in row[:4]]
            if max(abs(x), abs(y), abs(width), abs(height)) <= 2.0:
                x *= input_size
                y *= input_size
                width *= input_size
                height *= input_size

            class_id = int(np.argmax(scores[index]))
            confidence = float(confidence_max[index])

            left = int((x - width / 2.0) * scale_x)
            top = int((y - height / 2.0) * scale_y)
            box_w = int(width * scale_x)
            box_h = int(height * scale_y)
            left = max(0, min(crop_w - 1, left))
            top = max(0, min(crop_h - 1, top))
            box_w = max(1, min(crop_w - left, box_w))
            box_h = max(1, min(crop_h - top, box_h))

            boxes.append([left, top, box_w, box_h])
            confidences.append(confidence)
            class_ids.append(class_id)

        if not boxes:
            return []

        indexes = []
        for class_id in sorted(set(class_ids)):
            group = [index for index, value in enumerate(class_ids) if value == class_id]
            selected = cv2.dnn.NMSBoxes(
                [boxes[index] for index in group], [confidences[index] for index in group],
                float(self.config.confidence_threshold), float(self.config.nms_threshold),
            )
            indexes.extend(group[int(index)] for index in np.asarray(selected).reshape(-1))
        indexes.sort(key=lambda index: confidences[index], reverse=True)
        detections = []
        for index in indexes[: max(1, int(self.config.max_detections or 20))]:
            class_id = class_ids[index]
            detections.append(
                {
                    "class_id": class_id,
                    "label": self._label_for(class_id),
                    "confidence": round(float(confidences[index]), 4),
                    "box": {
                        "x": int(boxes[index][0]),
                        "y": int(boxes[index][1]),
                        "width": int(boxes[index][2]),
                        "height": int(boxes[index][3]),
                    },
                }
            )
        return detections

    def _normalize_output(self, output: Any) -> np.ndarray:
        if isinstance(output, (tuple, list)):
            output = output[0]
        predictions = np.asarray(output)
        predictions = np.squeeze(predictions)
        if predictions.ndim == 1:
            predictions = predictions.reshape(1, -1)
        if predictions.ndim == 3:
            predictions = np.squeeze(predictions, axis=0)
        if predictions.ndim != 2:
            return np.empty((0, 0), dtype=np.float32)
        if predictions.shape[0] < predictions.shape[1] and predictions.shape[0] in {6, 7, 84, 85}:
            predictions = predictions.T
        return predictions.astype(np.float32, copy=False)

    def _build_detection_result(
        self,
        detections: list[dict[str, Any]],
        *,
        inference_ms: float,
        submitted_at: Optional[float],
        roi: Optional[dict[str, int]],
    ) -> dict[str, Any]:
        person_ids = set(self.config.person_class_ids)
        people = [item for item in detections if int(item["class_id"]) in person_ids]
        confirmed_people = [item for item in people if item.get("track_confirmed")]
        eligible_people = [item for item in confirmed_people
                           if float(item.get('confidence', 0)) >= self.config.person_confirm_threshold]
        count_review = self._count_review.update(len(eligible_people), submitted_at)
        objects = [item for item in detections if int(item["class_id"]) not in person_ids]
        max_dwell_seconds = max(
            [float(item.get("dwell_seconds", 0.0) or 0.0) for item in detections],
            default=0.0,
        )
        if people:
            best = max(people, key=lambda item: float(item["confidence"]))
            state = "person"
            confidence = float(best["confidence"])
            reason = "ai_person_detected"
        elif objects:
            best = max(objects, key=lambda item: float(item["confidence"]))
            state = "object"
            confidence = float(best["confidence"])
            reason = "ai_object_detected"
        else:
            state = "none"
            confidence = 0.0
            reason = "ai_no_target"

        return {
            "enabled": True,
            "backend": self.config.backend,
            "status": "inferred",
            "state": state,
            "detected": state == "person",
            "confidence": round(confidence, 4),
            "reason": reason,
            "detections": detections,
            "target_count": len(people),
            "person_count": len(people),
            "confirmed_person_count": len(confirmed_people),
            'count_eligible_person_count': len(eligible_people),
            **count_review,
            "active_track_ids": sorted(int(item["track_id"]) for item in detections if item.get("track_id") is not None),
            "object_count": len(objects),
            "object_labels": sorted({str(item.get("label") or "") for item in objects if item.get("label")}),
            "max_dwell_seconds": round(max_dwell_seconds, 2),
            "inference_ms": inference_ms,
            "tracker": "iou_two_stage",
            "preprocessing": "letterbox_lower_detail" if self.config.backend == "opencv_dnn_onnx" else "backend_native",
            "count_scope": "visible_person_detections_not_verified_occupancy_count",
            "submitted_at": submitted_at,
            "updated_at": time.time(),
            "roi": roi,
        }

    def annotate_frame(self, frame: np.ndarray, result: dict[str, Any]) -> np.ndarray:
        annotated = frame.copy()
        if annotated.size == 0:
            return annotated

        roi = result.get("roi") if isinstance(result, dict) else None
        offset_x = int((roi or {}).get("x", 0) or 0) if isinstance(roi, dict) else 0
        offset_y = int((roi or {}).get("y", 0) or 0) if isinstance(roi, dict) else 0
        if isinstance(roi, dict):
            self._draw_rect(
                annotated,
                {
                    "x": offset_x,
                    "y": offset_y,
                    "width": int(roi.get("width", 0) or 0),
                    "height": int(roi.get("height", 0) or 0),
                },
                color=(255, 180, 0),
                label="AI ROI",
            )

        for detection in (result.get("detections") or []) if isinstance(result, dict) else []:
            if not isinstance(detection, dict):
                continue
            box = detection.get("box") or {}
            if not isinstance(box, dict):
                continue
            label = str(detection.get("label") or "target")
            text = self._annotation_label(detection)
            self._draw_rect(
                annotated,
                {
                    "x": offset_x + int(box.get("x", 0) or 0),
                    "y": offset_y + int(box.get("y", 0) or 0),
                    "width": int(box.get("width", 0) or 0),
                    "height": int(box.get("height", 0) or 0),
                },
                color=(0, 220, 120) if label == "person" else (80, 160, 255),
                label=text,
            )
        return annotated

    def _draw_rect(self, image: np.ndarray, box: dict[str, int], *, color: tuple[int, int, int], label: str):
        h, w = image.shape[:2]
        x1 = max(0, min(w - 1, int(box.get("x", 0) or 0)))
        y1 = max(0, min(h - 1, int(box.get("y", 0) or 0)))
        x2 = max(x1 + 1, min(w, x1 + int(box.get("width", 0) or 0)))
        y2 = max(y1 + 1, min(h, y1 + int(box.get("height", 0) or 0)))
        cv2.rectangle(image, (x1, y1), (x2 - 1, y2 - 1), color, 2)
        if label:
            text_y = max(12, y1 - 4)
            cv2.putText(
                image,
                label,
                (x1, text_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                color,
                1,
                cv2.LINE_AA,
            )

    def _annotation_label(self, detection: dict[str, Any]) -> str:
        label = str(detection.get("label") or "target")
        confidence = detection.get("confidence")
        parts = [f"{label} {float(confidence):.2f}" if isinstance(confidence, (float, int)) else label]
        track_id = detection.get("track_id")
        if track_id is not None:
            parts.append(f"#{track_id}")
        dwell_seconds = detection.get("dwell_seconds")
        if isinstance(dwell_seconds, (float, int)):
            parts.append(f"{float(dwell_seconds):.1f}s")
        return " ".join(parts)

    def _crop_roi(self, frame: np.ndarray, roi: ROI, *, mask: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
        region = self._roi_view(frame, roi, mask)
        return self._snapshot_roi(*region) if region is not None else None

    @staticmethod
    def _roi_view(frame, roi, mask):
        h, w = frame.shape[:2]
        x1 = max(0, int(roi.x))
        y1 = max(0, int(roi.y))
        x2 = min(w, int(roi.x + roi.width))
        y2 = min(h, int(roi.y + roi.height))
        if x2 <= x1 or y2 <= y1:
            return None
        crop = frame[y1:y2, x1:x2]
        if mask is None or mask.size == 0 or mask.shape[0] < y2 or mask.shape[1] < x2:
            return crop, None
        roi_mask = mask[y1:y2, x1:x2].astype(np.uint8, copy=False)
        if not np.any(roi_mask):
            return None
        return crop, roi_mask

    @staticmethod
    def _snapshot_roi(crop, roi_mask):
        if roi_mask is None:
            return crop.copy()
        return cv2.bitwise_and(crop, crop, mask=roi_mask)

    def _label_for(self, class_id: int) -> str:
        if 0 <= class_id < len(self.config.labels):
            return self.config.labels[class_id]
        return f"class_{class_id}"

    def _status_result(self, status: str, *, reason: str = "") -> dict[str, Any]:
        return {
            "enabled": bool(self.config.enabled),
            "backend": self.config.backend,
            "status": status,
            "state": "unknown" if self.config.enabled else "disabled",
            "detected": False,
            "confidence": 0.0,
            "reason": reason or status,
            "detections": [],
            "target_count": 0,
        }

    def _roi_payload(self, roi: ROI) -> dict[str, int]:
        return {
            "x": int(roi.x),
            "y": int(roi.y),
            "width": int(roi.width),
            "height": int(roi.height),
        }
