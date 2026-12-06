"""Evaluate supplied stills and summarize CSV evidence; never treat it as field accuracy."""
from pathlib import Path
import csv
import hashlib
import json
import sys
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector


def main():
    evidence = ROOT / "data/field-feedback/20261126"
    output = ROOT / "logs/field-fix-20261126"
    output.mkdir(parents=True, exist_ok=True)
    detector = AIVisionDetector(AIVisionConfig(enabled=True, input_size=640,
        model_path=str(ROOT / "assets/models/yolov8n.onnx")))
    results = []
    paths = list(evidence.rglob("姿势截图/*.jpg")) + list(evidence.rglob("BUG03*.jpg")) + list(evidence.rglob("BUG04*.jpg"))
    for path in paths:
        frame = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        # Reproduce the previous square stretch on identical source pixels.
        net = detector._load_model()
        net.setInput(cv2.dnn.blobFromImage(frame, 1 / 255, (640, 640), swapRB=True, crop=False))
        old = detector._parse_yolo_output(net.forward(), crop_shape=frame.shape[:2], input_size=640)
        started = time.perf_counter()
        fixed = detector._infer(frame)
        elapsed = round((time.perf_counter() - started) * 1000, 2)
        result = detector._build_detection_result(fixed, inference_ms=elapsed, submitted_at=time.time(), roi=None)
        preview = detector.annotate_frame(frame, result)
        (output / (path.stem + "-fixed.jpg")).write_bytes(cv2.imencode(".jpg", preview)[1].tobytes())
        people = lambda items: [d for d in items if d["class_id"] == 0]
        best = lambda items: max([d["confidence"] for d in people(items)], default=0)
        results.append({"sample": path.name, "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "image_shape": list(frame.shape), "previous_person_confidence": best(old),
            "fixed_person_confidence": best(fixed), "fixed_person_count": len(people(fixed)),
            "fixed_confirmed_at_0_55": sum(d["confidence"] >= .55 for d in people(fixed)),
            "inference_ms": elapsed, "fixed_detections": fixed,
            "annotation_note": "The image named 05-多人遮挡.jpg shows an empty cabin; do not count it as a three-person positive."
                 if path.name == "05-多人遮挡.jpg" else "Still-image inspection only; no continuity or camera ROI equivalence guarantee."})
    frame_csv = next(evidence.rglob("帧级时间戳诊断.csv"))
    rows = list(csv.DictReader(frame_csv.open(encoding="utf-8-sig")))
    unavailable = [r for r in rows if r["共识"] == "unavailable"]
    report = {"scope": "provided_still_images_not_independent_field_accuracy", "model_weights_changed": False,
        "preprocessing": "letterbox_full_view_plus_lower_detail_class_aware_nms",
        "person_threshold_unchanged": .55, "results": results,
        "csv_observations": {"frame_samples": len(rows), "unavailable_consensus_samples": len(unavailable),
            "unavailable_with_source_age_below_3s": sum(float(r["墙钟"]) - float(r["submitted_at"]) <= 3 for r in unavailable),
            "max_poll_gap_seconds": round(max(float(rows[i]["墙钟"]) - float(rows[i-1]["墙钟"]) for i in range(1, len(rows))), 3),
            "limitations": "No updated_at, door/scene validity or internal thread timing in this CSV; cannot establish periodic stall root cause."}}
    (output / "field-image-check.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
