from pathlib import Path
import sys
import time

import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector  # noqa: E402
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor  # noqa: E402
from backend.core.roi_manager import ROI  # noqa: E402


def make_roi() -> ROI:
    return ROI(
        id="detection_1",
        name="detection",
        type="detection",
        x=0,
        y=0,
        width=32,
        height=32,
    )


def test_ai_vision_detector_is_safe_when_disabled():
    detector = AIVisionDetector(AIVisionConfig(enabled=False))
    frame = np.zeros((32, 32, 3), dtype=np.uint8)

    result = detector.update(frame, make_roi())

    assert result["status"] == "disabled"
    assert result["detected"] is False


def test_ai_vision_detector_reports_missing_model_without_starting_inference():
    detector = AIVisionDetector(
        AIVisionConfig(
            enabled=True,
            model_path=str(PROJECT_ROOT / "missing-model.onnx"),
        )
    )
    frame = np.zeros((32, 32, 3), dtype=np.uint8)

    result = detector.update(frame, make_roi(), candidate_state="person")

    assert result["status"] == "model_missing"
    assert result["reason"] == "model_path_not_found"
    assert result["detected"] is False


def test_yolo_output_parser_identifies_person_detection():
    detector = AIVisionDetector(
        AIVisionConfig(
            enabled=True,
            model_path="placeholder.onnx",
            confidence_threshold=0.3,
        )
    )
    output = np.zeros((1, 84, 1), dtype=np.float32)
    output[0, 0, 0] = 160.0
    output[0, 1, 0] = 160.0
    output[0, 2, 0] = 80.0
    output[0, 3, 0] = 120.0
    output[0, 4, 0] = 0.9

    detections = detector._parse_yolo_output(output, crop_shape=(64, 64), input_size=320)

    assert len(detections) == 1
    assert detections[0]["class_id"] == 0
    assert detections[0]["label"] == "person"


def test_opencv_dnn_backend_uses_configured_engine(monkeypatch):
    calls = []

    def fake_load_onnx_net(path, *, engine="auto"):
        calls.append((path, engine))

        class FakeNet:
            def setInput(self, _blob):
                return None

            def forward(self):
                return np.empty((0, 0), dtype=np.float32)

        return FakeNet()

    monkeypatch.setattr("backend.core.ai_vision_detector.load_onnx_net", fake_load_onnx_net)

    detector = AIVisionDetector(
        AIVisionConfig(
            enabled=True,
            backend="opencv_dnn_onnx",
            model_path="model.onnx",
            dnn_engine="classic",
        )
    )

    detector._infer(np.zeros((64, 64, 3), dtype=np.uint8))

    assert calls == [("model.onnx", "classic")]


def test_ultralytics_backend_returns_person_detection():
    class FakeBoxes:
        xyxy = np.array([[10, 20, 60, 120]], dtype=np.float32)
        conf = np.array([0.82], dtype=np.float32)
        cls = np.array([0], dtype=np.float32)

    class FakeResult:
        boxes = FakeBoxes()

    class FakeModel:
        def __call__(self, image, imgsz=None, conf=None, verbose=False):
            return [FakeResult()]

    detector = AIVisionDetector(
        AIVisionConfig(
            enabled=True,
            backend="ultralytics_yolo",
            model_path="fake-model.pt",
            confidence_threshold=0.35,
        ),
        model_factory=lambda _path: FakeModel(),
    )

    frame = np.zeros((160, 120, 3), dtype=np.uint8)
    detections = detector._infer(frame)

    assert detections == [
        {
            "class_id": 0,
            "label": "person",
            "confidence": 0.82,
            "box": {"x": 10, "y": 20, "width": 50, "height": 100},
        }
    ]


def test_ultralytics_backend_keeps_supported_object_detection():
    class FakeBoxes:
        xyxy = np.array([[5, 8, 25, 28]], dtype=np.float32)
        conf = np.array([0.74], dtype=np.float32)
        cls = np.array([24], dtype=np.float32)

    class FakeResult:
        boxes = FakeBoxes()

    class FakeModel:
        def __call__(self, image, imgsz=None, conf=None, verbose=False):
            return [FakeResult()]

    detector = AIVisionDetector(
        AIVisionConfig(
            enabled=True,
            backend="ultralytics_yolo",
            model_path="fake-model.pt",
            confidence_threshold=0.35,
        ),
        model_factory=lambda _path: FakeModel(),
    )

    detections = detector._infer(np.zeros((64, 64, 3), dtype=np.uint8))

    assert detections[0]["class_id"] == 24
    assert detections[0]["label"] == "backpack"
    assert detections[0]["confidence"] == 0.74


def test_ultralytics_backend_reports_unavailable_dependency():
    detector = AIVisionDetector(
        AIVisionConfig(
            enabled=True,
            backend="ultralytics_yolo",
            model_path="fake-model.pt",
        ),
        model_factory=lambda _path: (_ for _ in ()).throw(RuntimeError("ultralytics_unavailable")),
    )

    try:
        detector._infer(np.zeros((64, 64, 3), dtype=np.uint8))
    except RuntimeError as exc:
        assert "ultralytics_unavailable" in str(exc)
    else:
        raise AssertionError("Expected ultralytics dependency error")


def test_detection_result_counts_people_and_objects_separately():
    detector = AIVisionDetector(AIVisionConfig(enabled=True, backend="ultralytics_yolo"))

    result = detector._build_detection_result(
        [
            {
                "class_id": 0,
                "label": "person",
                "confidence": 0.82,
                "track_id": 3,
                "dwell_seconds": 6.5,
                "box": {"x": 10, "y": 20, "width": 50, "height": 100},
            },
            {
                "class_id": 24,
                "label": "backpack",
                "confidence": 0.74,
                "track_id": 4,
                "dwell_seconds": 12.0,
                "box": {"x": 5, "y": 8, "width": 20, "height": 20},
            },
        ],
        inference_ms=4.2,
        submitted_at=123.0,
        roi={"x": 1, "y": 2, "width": 80, "height": 120},
    )

    assert result["state"] == "person"
    assert result["target_count"] == 1
    assert result["person_count"] == 1
    assert result["object_count"] == 1
    assert result["object_labels"] == ["backpack"]
    assert result["max_dwell_seconds"] == 12.0


def test_detection_result_reports_object_state_without_person():
    detector = AIVisionDetector(AIVisionConfig(enabled=True, backend="ultralytics_yolo"))

    result = detector._build_detection_result(
        [
            {
                "class_id": 24,
                "label": "backpack",
                "confidence": 0.74,
                "box": {"x": 5, "y": 8, "width": 20, "height": 20},
            },
        ],
        inference_ms=4.2,
        submitted_at=123.0,
        roi=None,
    )

    assert result["state"] == "object"
    assert result["detected"] is False
    assert result["target_count"] == 0
    assert result["person_count"] == 0
    assert result["object_count"] == 1
    assert result["reason"] == "ai_object_detected"


def test_annotate_frame_draws_roi_and_detection_boxes():
    detector = AIVisionDetector(AIVisionConfig(enabled=True))
    frame = np.zeros((80, 100, 3), dtype=np.uint8)
    result = {
        "roi": {"x": 10, "y": 5, "width": 70, "height": 60},
        "detections": [
            {
                "label": "person",
                "confidence": 0.82,
                "box": {"x": 5, "y": 10, "width": 20, "height": 30},
            }
        ],
    }

    annotated = detector.annotate_frame(frame, result)

    assert annotated is not frame
    assert np.any(annotated != frame)
    assert np.any(frame == 0)


def test_annotation_label_includes_track_and_dwell_metadata():
    detector = AIVisionDetector(AIVisionConfig(enabled=True))

    label = detector._annotation_label(
        {
            "label": "person",
            "confidence": 0.82,
            "track_id": 7,
            "dwell_seconds": 3.5,
        }
    )

    assert label == "person 0.82 #7 3.5s"


def test_tracking_assigns_stable_id_and_accumulates_dwell_seconds():
    detector = AIVisionDetector(AIVisionConfig(enabled=True))
    first = [
        {
            "class_id": 0,
            "label": "person",
            "confidence": 0.82,
            "box": {"x": 10, "y": 10, "width": 20, "height": 30},
        }
    ]
    second = [
        {
            "class_id": 0,
            "label": "person",
            "confidence": 0.84,
            "box": {"x": 12, "y": 11, "width": 20, "height": 30},
        }
    ]

    tracked_first = detector._apply_lightweight_tracking(first, now=100.0)
    tracked_second = detector._apply_lightweight_tracking(second, now=102.5)

    assert tracked_first[0]["track_id"] == tracked_second[0]["track_id"]
    assert tracked_first[0]["dwell_seconds"] == 0.0
    assert tracked_second[0]["dwell_seconds"] == 2.5


def test_tracking_creates_new_id_for_distant_target():
    detector = AIVisionDetector(AIVisionConfig(enabled=True))

    first = detector._apply_lightweight_tracking(
        [
            {
                "class_id": 0,
                "label": "person",
                "confidence": 0.82,
                "box": {"x": 10, "y": 10, "width": 20, "height": 30},
            }
        ],
        now=100.0,
    )
    second = detector._apply_lightweight_tracking(
        [
            {
                "class_id": 0,
                "label": "person",
                "confidence": 0.84,
                "box": {"x": 80, "y": 80, "width": 20, "height": 30},
            }
        ],
        now=101.0,
    )

    assert first[0]["track_id"] != second[0]["track_id"]
    assert second[0]["dwell_seconds"] == 0.0


def test_monitor_fuses_ai_person_review_into_occupancy_score():
    class FakeAIDetector:
        def update(self, *_args, **_kwargs):
            instant = time.time()
            return {
                "enabled": True,
                "backend": "test",
                "status": "inferred",
                "state": "person",
                "detected": True,
                "confidence": 0.88,
                "reason": "ai_person_detected",
                "detections": [{"class_id": 0, "label": "person", "confidence": 0.88}],
                "target_count": 1,
                "inference_ms": 4.2,
                "submitted_at": instant,
                "updated_at": instant,
            }

        def reset(self):
            pass

        def close(self):
            pass

        def get_status(self):
            return {"enabled": True, "status": "inferred"}

    monitor = ElevatorMonitor(
        ElevatorConfig(
            ai_vision_enabled=True,
            ai_vision_person_confirm_threshold=0.55,
        )
    )
    monitor.set_detection_roi(0, 0, 32, 32)
    monitor.ai_vision_detector = FakeAIDetector()
    frame = np.zeros((32, 32, 3), dtype=np.uint8)

    score = monitor._score_people(frame)

    assert score["state"] == "person"
    assert score["detected"] is True
    assert score["reason"] == "ai_model_person_review"
    assert score["ai"]["status"] == "inferred"
    assert score["features"]["ai_review"]["inference_ms"] == 4.2
