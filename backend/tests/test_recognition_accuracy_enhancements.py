"""Tests for accuracy enhancements #2 (IoU tracker + smoking window) and #3 (door NCC + bounded occlusion hold)."""
import time

import numpy as np

from backend.core.ai_vision_detector import AIVisionConfig, AIVisionDetector
from backend.core.door_detector import AdaptiveDoorDetector, DoorROI, DoorState
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.smoking_detector import SmokingConsensus, SmokingModel, SmokingSettings
from backend.core.state_machine import ElevatorState


def test_1080p_tracker_retains_track_id_beyond_40px_with_iou_and_normalized_distance():
    detector = AIVisionDetector(AIVisionConfig(enabled=True, confidence_threshold=0.35, person_confirm_threshold=0.55))

    frame1 = detector._apply_lightweight_tracking(
        [{"class_id": 0, "label": "person", "confidence": 0.88, "box": {"x": 200, "y": 150, "width": 180, "height": 420}}],
        now=100.0,
        roi_shape=(1080, 1920),
    )
    assert len(frame1) == 1
    tid = frame1[0]["track_id"]
    assert frame1[0]["track_confirmed"] is False

    # Move center by 70px (> old 40px limit) while still strongly overlapping on 1080p.
    frame2 = detector._apply_lightweight_tracking(
        [{"class_id": 0, "label": "person", "confidence": 0.90, "box": {"x": 270, "y": 150, "width": 180, "height": 420}}],
        now=101.0,
        roi_shape=(1080, 1920),
    )
    assert frame2[0]["track_id"] == tid
    assert frame2[0]["track_hits"] == 2
    assert frame2[0]["track_confirmed"] is True
    assert frame2[0]["dwell_seconds"] == 1.0


def test_bytetrack_stage2_recovers_brief_low_confidence_dip_without_confirming_isolated_noise():
    detector = AIVisionDetector(AIVisionConfig(enabled=True, confidence_threshold=0.35, person_confirm_threshold=0.55))

    # Isolated low-score noise twice must never form a confirmed track.
    n1 = detector._apply_lightweight_tracking(
        [{"class_id": 0, "label": "person", "confidence": 0.38, "box": {"x": 30, "y": 30, "width": 60, "height": 120}}],
        now=10.0,
        roi_shape=(480, 640),
    )
    n2 = detector._apply_lightweight_tracking(
        [{"class_id": 0, "label": "person", "confidence": 0.39, "box": {"x": 32, "y": 30, "width": 60, "height": 120}}],
        now=11.0,
        roi_shape=(480, 640),
    )
    assert n1[0]["track_id"] is None and n1[0]["track_confirmed"] is False
    assert n2[0]["track_id"] is None and n2[0]["track_confirmed"] is False

    # Establish a real high-score track, then dip to 0.40 on crouching/occlusion frame.
    t1 = detector._apply_lightweight_tracking(
        [{"class_id": 0, "label": "person", "confidence": 0.85, "box": {"x": 200, "y": 100, "width": 90, "height": 200}}],
        now=20.0,
        roi_shape=(480, 640),
    )
    tid = t1[0]["track_id"]
    t2 = detector._apply_lightweight_tracking(
        [{"class_id": 0, "label": "person", "confidence": 0.40, "box": {"x": 206, "y": 125, "width": 90, "height": 170}}],
        now=21.0,
        roi_shape=(480, 640),
    )
    assert t2[0]["track_id"] == tid
    assert t2[0]["track_confirmed"] is True
    assert t2[0]["recovered_by_low_score"] is True
    assert t2[0]["dwell_seconds"] == 1.0


def test_smoking_consensus_tolerates_single_brief_miss_and_resets_on_two_misses():
    settings = SmokingSettings(min_samples=3, confirm_seconds=2.0)
    consensus = SmokingConsensus()

    assert consensus.observe(100.0, [{"track_id": 1, "confidence": 0.9}], settings, now=0.0) is None
    assert consensus.observe(101.0, [{"track_id": 1, "confidence": 0.9}], settings, now=1.0) is None
    # Single brief miss (e.g. hand blocks cigarette for 1 frame) should NOT reset established 2 hits.
    assert consensus.observe(102.0, [], settings, now=2.0) is None
    event = consensus.observe(103.0, [{"track_id": 1, "confidence": 0.9}], settings, now=3.0)
    assert event is not None
    assert event["observation_count"] == 3

    # 2 consecutive misses DO reset history.
    c2 = SmokingConsensus()
    assert c2.observe(200.0, [{"track_id": 2, "confidence": 0.9}], settings, now=10.0) is None
    assert c2.observe(201.0, [{"track_id": 2, "confidence": 0.9}], settings, now=11.0) is None
    assert c2.observe(202.0, [], settings, now=12.0) is None
    assert c2.observe(203.0, [], settings, now=13.0) is None
    assert c2.observe(204.0, [{"track_id": 2, "confidence": 0.9}], settings, now=14.0) is None


def test_smoking_model_prioritizes_largest_people_first(monkeypatch):
    model = SmokingModel.__new__(SmokingModel)
    seen_crops = []

    class DummyNet:
        def setInput(self, blob):
            seen_crops.append(blob.shape)

        def forward(self):
            return np.zeros((1, 5, 1), dtype=np.float32)

    model.net = DummyNet()
    frame = np.full((360, 640, 3), 80, dtype=np.uint8)
    # 5 people where the largest foreground person is last in list
    people = [
        {"track_id": 1, "box": {"x": 10, "y": 10, "width": 20, "height": 40}},
        {"track_id": 2, "box": {"x": 50, "y": 10, "width": 25, "height": 40}},
        {"track_id": 3, "box": {"x": 100, "y": 10, "width": 30, "height": 40}},
        {"track_id": 4, "box": {"x": 150, "y": 10, "width": 35, "height": 40}},
        {"track_id": 5, "box": {"x": 220, "y": 40, "width": 120, "height": 240}},
    ]
    observed_heights = []
    orig_resize = __import__("cv2").resize

    def spy_resize(src, dsize, *args, **kwargs):
        observed_heights.append(src.shape[:2])
        return orig_resize(src, dsize, *args, **kwargs)

    monkeypatch.setattr("backend.core.smoking_detector.cv2.resize", spy_resize)
    model.detect(frame, people, 0.65)
    assert len(observed_heights) == 4
    # Largest person (height 240 -> upper half 120x120) must be processed first
    assert observed_heights[0] == (120, 120)


def test_door_ncc_closed_template_resists_lighting_shift_and_detects_dark_open():
    detector = AdaptiveDoorDetector(variance_threshold=500.0, consecutive_frames=2)
    roi = DoorROI(x=40, y=20, width=80, height=120)
    detector.set_roi(roi)

    # Create textured closed door (vertical seam + brushed pattern)
    closed_frame = np.full((180, 200, 3), 90, dtype=np.uint8)
    closed_frame[20:140, 78:82] = 45
    closed_frame[20:140, 40:120:2] = 110

    cap = detector.capture_closed_reference([closed_frame, closed_frame.copy(), closed_frame.copy()])
    assert cap["verified"] is True

    # Global brightness boost + harsh reflection would fail pure variance, but NCC matches closed structure.
    bright_closed = np.clip(closed_frame.astype(np.int16) + 55, 0, 255).astype(np.uint8)
    for _ in range(3):
        det = detector.detect_state(bright_closed)
        assert det.state == DoorState.CLOSED
        assert det.template_similarity is not None and det.template_similarity >= 0.85

    # Dark empty hallway on door open: very low variance, but structural NCC drops cleanly -> OPEN.
    dark_open = np.full((180, 200, 3), 12, dtype=np.uint8)
    d1 = detector.detect_state(dark_open)
    assert d1.state == DoorState.OPENING
    d2 = detector.detect_state(dark_open)
    assert d2.state == DoorState.OPEN
    assert d2.template_similarity is not None and d2.template_similarity < 0.62


def test_door_person_occlusion_hold_is_strictly_bounded_and_releases():
    detector = AdaptiveDoorDetector(
        variance_threshold=300.0,
        consecutive_frames=2,
        max_occlusion_hold_seconds=3.0,
    )
    detector.set_roi(DoorROI(x=20, y=10, width=60, height=100))

    closed_frame = np.full((140, 120, 3), 50, dtype=np.uint8)
    assert detector.detect_state(closed_frame).state == DoorState.CLOSED

    rng = np.random.default_rng(7)
    noisy_frame = np.zeros((140, 120, 3), dtype=np.uint8)
    noisy_frame[10:110, 20:80] = rng.integers(0, 256, (100, 60, 3), dtype=np.uint8)

    # Hold up to 3.0s (3 steps x 1.0s) when a person occludes the closed door ROI.
    for _ in range(3):
        det = detector.detect_state(noisy_frame, person_occluding_door=True, delta_seconds=1.0)
        assert det.state == DoorState.CLOSED
        assert det.occlusion_held is True

    # Once elapsed reaches cap (3.0s), release strictly to avoid permanent door/obstruction miss.
    det_after_cap1 = detector.detect_state(noisy_frame, person_occluding_door=True, delta_seconds=1.0)
    assert det_after_cap1.occlusion_held is False
    assert det_after_cap1.state == DoorState.OPENING

    det_after_cap2 = detector.detect_state(noisy_frame, person_occluding_door=True, delta_seconds=1.0)
    assert det_after_cap2.state == DoorState.OPEN


def test_elevator_monitor_uses_person_overlap_to_protect_trap_timer(monkeypatch):
    monitor = ElevatorMonitor(ElevatorConfig(ai_vision_enabled=True, door_consecutive_frames=2, suspect_threshold=90))
    monitor.set_detection_roi(0, 0, 200, 160)
    monitor.set_door_roi(60, 20, 60, 120)
    monitor.state_machine.context.state = ElevatorState.SUSPECT
    monitor.state_machine.context.trap_timer = 40.0

    # Prime AI occupancy score and pre-seed evidence consensus so trap_timer stays active
    now = time.time()
    monitor.evidence_consensus._samples.extend([
        (now - 7.5, "person"),
        (now - 5.0, "person"),
        (now - 2.5, "person"),
    ])
    monitor.evidence_consensus._last_observation_at = now - 2.5
    monitor.evidence_consensus._positive_since = now - 8.5
    monitor._last_occupancy_score = {
        "ai": {
            "status": "inferred",
            "submitted_at": now - 0.3,
            "updated_at": now - 0.1,
            "roi": {"x": 0, "y": 0, "width": 200, "height": 160},
            "detections": [
                {
                    "class_id": 0,
                    "label": "person",
                    "confidence": 0.92,
                    "track_confirmed": True,
                    "box": {"x": 55, "y": 15, "width": 70, "height": 130},
                }
            ],
        }
    }

    assert monitor._is_person_occluding_door(monitor.roi_manager.get_door_roi()) is True

    monkeypatch.setattr(monitor, "_get_elapsed_state_seconds", lambda: 1.0)
    monkeypatch.setattr(monitor, "_detect_motion_regions", lambda frame: {"configured": False, "is_running": False})
    monkeypatch.setattr(monitor.motion_detector, "detect", lambda frame: (False, {"flow_mag": 0.0, "diff_ratio": 0.0}))
    sample_offsets = iter([0.3, 0.05])

    def fake_score(frame, delta_seconds=1.0):
        t = time.time() - next(sample_offsets, 0.01)
        ai = {
            "status": "inferred",
            "submitted_at": t - 0.05,
            "updated_at": t,
            "roi": {"x": 0, "y": 0, "width": 200, "height": 160},
            "detections": monitor._last_occupancy_score["ai"]["detections"],
        }
        return {
            "state": "person",
            "detected": True,
            "confidence": 0.92,
            "source": "ai_model",
            "ai": ai,
            "features": {},
        }

    monkeypatch.setattr(monitor, "_score_people", fake_score)
    monkeypatch.setattr(monitor, "_assess_scene_health", lambda frame: {"level": "healthy", "reason": ""})

    rng = np.random.default_rng(99)
    frame = np.full((180, 220, 3), 120, dtype=np.uint8)
    frame[20:140, 60:120] = rng.integers(0, 256, (120, 60, 3), dtype=np.uint8)

    for _ in range(3):
        monitor._process_frame_impl(frame)

    assert monitor.state_machine.context.trap_timer > 40.0
    assert monitor.get_latest_stats()["door"]["occlusion_held"] is True
