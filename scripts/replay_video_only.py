"""Replay local footage through model, door, motion and alarm logic, without notifications."""
from __future__ import annotations

import argparse
from dataclasses import fields
from datetime import datetime
import json
import math
from pathlib import Path
import sys
import time
from unittest.mock import patch

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.roi_manager import ROI
from backend.models.config import SystemConfig


def replay(video: Path, roi_config: Path, output: Path, config_path: Path, sample_seconds: float = 0.1) -> dict:
    if not video.is_file():
        raise ValueError("Replay only accepts an existing local video")
    if sample_seconds <= 0 or sample_seconds > 3:
        raise ValueError("sample_seconds must be > 0 and <= 3 to retain fresh evidence")
    scene = json.loads(roi_config.read_text(encoding="utf-8-sig"))
    config = SystemConfig.load(str(config_path))
    allowed = {field.name for field in fields(ElevatorConfig)}
    monitor_config = ElevatorConfig(**{key: value for key, value in scene.get("config", {}).items() if key in allowed})
    for name in ("ai_vision_backend", "ai_vision_model_path", "ai_vision_input_size", "ai_vision_confidence_threshold",
                 "ai_vision_nms_threshold", "ai_vision_person_confirm_threshold", "ai_vision_dnn_engine"):
        setattr(monitor_config, name, getattr(config, name))
    model = Path(monitor_config.ai_vision_model_path)
    monitor_config.ai_vision_model_path = str(model if model.is_absolute() else ROOT / model)
    monitor_config.ai_vision_enabled = True
    monitor = ElevatorMonitor(monitor_config)
    for index, raw_roi in enumerate(scene.get("rois", [])):
        monitor.roi_manager.add_roi(ROI.from_dict({"id": str(index), "name": raw_roi["type"], **raw_roi}))
    if monitor.roi_manager.get_detection_roi() is None or monitor.roi_manager.get_door_roi() is None:
        raise ValueError("Replay requires cabin detection and door ROIs measured on this exact video")
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError("Cannot open video; if the codec rejects Chinese paths, use a short ASCII filename")
    fps = float(capture.get(cv2.CAP_PROP_FPS))
    if not math.isfinite(fps) or fps <= 0:
        capture.release()
        raise ValueError("Video must have a valid frame rate")
    observations, alarms = [], []
    simulated = [time.time()]
    detector = monitor.ai_vision_detector
    cached_result = {}
    cached_generation = [-1]

    def infer_on_source_frame(frame, roi, *, mask=None, **_kwargs):
        if cached_generation[0] == detector._generation and cached_result and simulated[0] - cached_result["submitted_at"] < config.ai_vision_min_interval_seconds:
            return dict(cached_result)
        crop = detector._crop_roi(frame, roi, mask=mask)
        if crop is None or crop.size == 0:
            raise ValueError("Invalid cabin ROI")
        started = time.perf_counter()
        detections = detector._infer(crop)
        detections = detector._apply_lightweight_tracking(detections, now=simulated[0], roi_shape=crop.shape[:2])
        result = detector._build_detection_result(
            detections, inference_ms=(time.perf_counter() - started) * 1000,
            submitted_at=simulated[0], roi=detector._roi_payload(roi))
        cached_result.clear()
        cached_result.update(result)
        cached_generation[0] = detector._generation
        return result

    detector.update = infer_on_source_frame
    monitor._is_running = True
    monitor._is_connected = True
    monitor._stream_state = "streaming"
    elapsed_seconds = [sample_seconds]
    monitor._get_elapsed_state_seconds = lambda: elapsed_seconds[0]
    monitor.register_callback("on_alarm", lambda *_args, **_kwargs: alarms.append({
        "video_seconds": round(simulated[0] - epoch, 3), "type": "suspected_trap"}))
    monitor.register_callback('on_door_block', lambda *_args, **kwargs: alarms.append({
        'video_seconds': round(simulated[0]-epoch, 3), 'type': 'door_block',
        'reason': kwargs.get('obstruction_reason', 'visible_stationary_target')}))
    monitor.register_callback('on_door_cycle', lambda *_args, **_kwargs: alarms.append({
        'video_seconds': round(simulated[0]-epoch, 3), 'type': 'door_cycle'}))
    epoch = simulated[0]
    frame_index, next_sample, last_seconds = 0, 0.0, None
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            seconds = frame_index / fps
            frame_index += 1
            if seconds + 1e-6 < next_sample:
                continue
            next_sample = seconds + sample_seconds
            elapsed_seconds[0] = seconds - last_seconds if last_seconds is not None else 0.0
            last_seconds = seconds
            simulated[0] = epoch + seconds
            monitor._latest_frame = frame
            monitor._last_frame_at = datetime.now()
            monitor._first_frame_received = True
            if seconds >= 1.0:
                monitor._stats["fps"] = max(1, round(fps))
            monitor.roi_manager.set_frame_shape(*frame.shape[:2])
            with patch("time.time", lambda: simulated[0]), patch("time.monotonic", lambda: seconds):
                monitor._process_frame(frame)
            stats = monitor.get_latest_stats()
            observations.append({"video_seconds": round(seconds, 3),
                                 "occupancy": stats.get("occupancy", {}),
                                 "consensus": stats.get("evidence_consensus", {}),
                                 "door": stats.get("door", {}), "motion": stats.get("motion", {}),
                                 'doorway': stats.get('doorway', {}), 'failed_closure': stats.get('failed_closure', {}),
                                 "state": monitor.state_machine.get_status()})
    finally:
        capture.release()
        detector.close()
        monitor._is_running = False
    report = {"scope": "offline_replay_no_notifications_not_accuracy_without_manual_labels",
              "video": str(video), "roi_config": str(roi_config), "sample_seconds": sample_seconds,
              "runtime": detector.get_status()["runtime_active"],
              "fallback": detector.get_status()["runtime_fallback"],
              "sample_count": len(observations), "alarms": alarms, "observations": observations}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--roi-config", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "config/video-only.json")
    parser.add_argument("--sample-seconds", type=float, default=0.1)
    parser.add_argument("--output", type=Path, default=ROOT / "logs/video-only/replay.json")
    args = parser.parse_args()
    report = replay(args.video, args.roi_config, args.output, args.config, args.sample_seconds)
    print(json.dumps({"sample_count": report["sample_count"], "alarms": report["alarms"], "output": str(args.output)}, ensure_ascii=True))
