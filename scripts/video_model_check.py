"""Run real local model inference and save an honest smoke-test report."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.models.config import SystemConfig


def check_model(config_path: Path, output: Path, resource_root: Path | None = None) -> dict:
    resource_root = resource_root or ROOT
    config = SystemConfig.load(str(config_path))
    model = Path(config.ai_vision_model_path)
    if not model.is_absolute():
        model = resource_root / model
    detector = AIVisionDetector(AIVisionConfig(
        enabled=True, model_path=str(model), backend=config.ai_vision_backend,
        input_size=config.ai_vision_input_size, dnn_engine=config.ai_vision_dnn_engine,
        confidence_threshold=config.ai_vision_confidence_threshold,
    ))
    image_path = resource_root / "data/validation/video-only/bus.jpg"
    photo = cv2.imdecode(np.frombuffer(image_path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR) if image_path.is_file() else None
    if photo is None:
        raise RuntimeError("Public smoke image missing; run scripts/prepare_video_model.py first")
    stripe = np.full((640, 640, 3), 80, dtype=np.uint8)
    cv2.rectangle(stripe, (260, 90), (360, 570), (220, 220, 220), -1)
    scenes = [("public_people_photo", photo, True),
              ("synthetic_empty", np.full((640, 640, 3), 100, dtype=np.uint8), False),
              ("synthetic_vertical_reflection", stripe, False)]
    results = []
    output.parent.mkdir(parents=True, exist_ok=True)
    for name, frame, expected_person in scenes:
        elapsed = []
        for _ in range(3):
            started = time.perf_counter()
            detections = detector._infer(frame)
            elapsed.append((time.perf_counter() - started) * 1000)
        people = [item for item in detections if item["class_id"] == 0
                  and item["confidence"] >= config.ai_vision_person_confirm_threshold]
        payload = detector._build_detection_result(
            detections, inference_ms=round(elapsed[-1], 2), submitted_at=time.time(), roi=None)
        preview = output.parent / f"{name}.jpg"
        annotated = detector.annotate_frame(frame, payload)
        ok, encoded = cv2.imencode(".jpg", annotated)
        if not ok:
            raise RuntimeError("Could not encode smoke preview")
        preview.write_bytes(encoded.tobytes())
        results.append({"scene": name, "expected_person": expected_person,
                        "confirmed_person_count": len(people), "passed": bool(people) == expected_person,
                        "inference_ms": [round(value, 2) for value in elapsed],
                        "detections": detections, "preview": str(preview)})
    report = {"scope": "model_smoke_only_not_field_accuracy", "model": str(model),
              "model_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
              "opencv_version": cv2.__version__, "input_size": config.ai_vision_input_size,
              "passed": all(result["passed"] for result in results), "scenes": results}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    detector.close()
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/video-only.json")
    parser.add_argument("--output", type=Path, default=ROOT / "logs/video-only/model-check.json")
    args = parser.parse_args()
    report = check_model(args.config, args.output)
    print(json.dumps(report, ensure_ascii=True, indent=2))
    raise SystemExit(0 if report["passed"] else 1)
