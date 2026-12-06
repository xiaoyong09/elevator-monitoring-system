# Supervision YOLO Vision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an optional Ultralytics YOLO backend to the existing AI vision detector as the first step toward Supervision-based ROI filtering, tracking, and evidence annotation.

**Architecture:** Extend `AIVisionDetector` with a lazy-loaded `ultralytics_yolo` backend while preserving the existing `opencv_dnn_onnx` path. Normalize model outputs into the current detection result contract so `ElevatorMonitor._fuse_occupancy_score()` does not need structural changes in the first slice.

**Tech Stack:** Python, OpenCV, NumPy, optional Ultralytics, optional Supervision, FastAPI config API, pytest.

---

## File Structure

- `backend/core/ai_vision_detector.py`: Add injectable model factory, `ultralytics_yolo` loading, output normalization, and optional Supervision conversion hook.
- `backend/api/config.py`: Accept `ultralytics_yolo` in config validation and preflight messaging.
- `tests/backend/test_ai_vision_detector.py`: Add deterministic tests using fake model results.
- `docs/supervision-yolo-vision-design.md`: Human-readable design.
- `docs/superpowers/plans/2026-06-26-supervision-yolo-vision.md`: This implementation plan.

## Task 1: Add Ultralytics YOLO Detection Normalization

**Files:**
- Modify: `tests/backend/test_ai_vision_detector.py`
- Modify: `backend/core/ai_vision_detector.py`

- [ ] **Step 1: Write the failing tests**

Add tests that inject a fake Ultralytics model and assert the current detector contract:

```python
def test_ultralytics_backend_returns_person_detection():
    from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
    from backend.core.roi_manager import ROI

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
```

Add a second test for non-person labels:

```python
def test_ultralytics_backend_keeps_supported_object_detection():
    from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector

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
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
python -m pytest tests/backend/test_ai_vision_detector.py::test_ultralytics_backend_returns_person_detection tests/backend/test_ai_vision_detector.py::test_ultralytics_backend_keeps_supported_object_detection -q
```

Expected: FAIL because `AIVisionDetector.__init__()` does not accept `model_factory` and `_load_model()` rejects `ultralytics_yolo`.

- [ ] **Step 3: Write minimal implementation**

Update `AIVisionDetector.__init__`:

```python
    def __init__(self, config: Optional[AIVisionConfig] = None, model_factory: Optional[Any] = None):
        self.config = config or AIVisionConfig()
        self._model_factory = model_factory
```

Update `_load_model()`:

```python
        if backend == "opencv_dnn_onnx":
            self._net = cv2.dnn.readNetFromONNX(self.config.model_path)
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
```

Update `_infer()`:

```python
        if backend == "ultralytics_yolo":
            results = net(crop, imgsz=size, conf=float(self.config.confidence_threshold), verbose=False)
            return self._parse_ultralytics_results(results, crop_shape=crop.shape[:2])
```

Add `_parse_ultralytics_results()` that reads `boxes.xyxy`, `boxes.conf`, and `boxes.cls`, clips boxes to the crop, skips confidence values below threshold, and returns the current detection item format.

- [ ] **Step 4: Run tests to verify they pass**

Run the same command as Step 2.

Expected: PASS.

## Task 2: Keep Missing Ultralytics Graceful

**Files:**
- Modify: `tests/backend/test_ai_vision_detector.py`
- Modify: `backend/core/ai_vision_detector.py`

- [ ] **Step 1: Write the failing test**

```python
def test_ultralytics_backend_reports_unavailable_dependency():
    from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector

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
```

- [ ] **Step 2: Run test to verify it fails for the current reason**

Run:

```bash
python -m pytest tests/backend/test_ai_vision_detector.py::test_ultralytics_backend_reports_unavailable_dependency -q
```

Expected: FAIL before Task 1 implementation or PASS after Task 1 if the error is propagated.

- [ ] **Step 3: Confirm worker-level behavior**

No extra production code is needed if `_worker_loop()` already catches exceptions and returns `status == "inference_error"`. Add a direct worker-loop helper only if this behavior is not already covered by existing tests.

- [ ] **Step 4: Run detector tests**

Run:

```bash
python -m pytest tests/backend/test_ai_vision_detector.py -q
```

Expected: PASS.

## Task 3: Accept Backend in Config Preflight

**Files:**
- Modify: `tests/backend/test_ai_vision_preflight_api.py`
- Modify: `backend/api/config.py`

- [ ] **Step 1: Write the failing test**

Add a test that sets `ai_vision_backend` to `ultralytics_yolo` and asserts preflight does not call it unsupported.

```python
def test_ai_vision_preflight_accepts_ultralytics_yolo_backend(client, app_context):
    config = app_context.config
    config.ai_vision_enabled = True
    config.ai_vision_backend = "ultralytics_yolo"
    config.ai_vision_model_path = "models/elevator-yolo.pt"

    response = client.get("/api/config/ai-vision/preflight")

    assert response.status_code == 200
    payload = response.json()
    assert payload["backend"] == "ultralytics_yolo"
    assert payload["status"] in {"warning", "ready"}
    assert "unsupported" not in payload.get("message", "").lower()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
python -m pytest tests/backend/test_ai_vision_preflight_api.py::test_ai_vision_preflight_accepts_ultralytics_yolo_backend -q
```

Expected: FAIL if the preflight only recognizes `opencv_dnn_onnx`.

- [ ] **Step 3: Update backend validation**

In `backend/api/config.py`, accept `ultralytics_yolo` in the same places that currently assume `opencv_dnn_onnx`. Keep unknown backend behavior conservative.

- [ ] **Step 4: Run test to verify it passes**

Run the same command as Step 2.

Expected: PASS.

## Task 4: Documentation and Verification

**Files:**
- Modify: `requirements.txt`
- Modify: `docs/智能视觉复核落地说明.md`

- [ ] **Step 1: Document optional dependencies**

Add commented optional dependency guidance rather than forcing the packaged install to pull GPU-heavy packages:

```text
# Optional AI vision backend:
# ultralytics>=8.0.0
# supervision>=0.20.0
```

- [ ] **Step 2: Update field instructions**

Add a short section explaining that `ultralytics_yolo` supports `.pt` models and remains optional.

- [ ] **Step 3: Run focused tests**

Run:

```bash
python -m pytest tests/backend/test_ai_vision_detector.py tests/backend/test_ai_vision_preflight_api.py -q
```

Expected: PASS.

- [ ] **Step 4: Run import smoke**

Run:

```bash
python -m pytest tests/backend/test_app_import.py -q
```

Expected: PASS.

## Self-Review

- The plan covers the first executable slice: optional Ultralytics backend support, output normalization, config/preflight acceptance, and docs.
- Supervision tracking and SAM-assisted calibration remain future phases in the design because they depend on a stable YOLO result contract.
- The tests avoid real model files and optional dependency installation by injecting fake model factories.
