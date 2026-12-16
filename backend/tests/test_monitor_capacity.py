"""Safety checks for shared inference and frame reuse."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from backend.core import ai_vision_detector as vision
from backend.core.door_detector import AdaptiveDoorDetector, DoorROI
from backend.core.doorway_obstruction import DoorwayObstruction
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.roi_manager import ROI


@pytest.fixture
def model(tmp_path, monkeypatch):
    path = tmp_path / 'test.onnx'
    path.touch()
    monkeypatch.setenv('ELEVATOR_AI_POOL_SIZE', '1')
    return vision.AIVisionConfig(enabled=True, model_path=str(path), input_size=640)


@pytest.mark.parametrize('raw, expected', [('0', 0), ('17', 0), ('bad', 0), (' 4 ', 4), ('16', 16)])
def test_thread_limit_is_opt_in(monkeypatch, raw, expected):
    setter = Mock()
    monkeypatch.setattr(cv2, 'setNumThreads', setter)
    monkeypatch.setenv('ELEVATOR_AI_POOL_SIZE', raw)
    assert vision.configure_monitor_threads() == expected
    if expected:
        setter.assert_called_once_with(1)
    else:
        setter.assert_not_called()


def job(detector):
    return dict(crop=np.zeros((48, 48, 3), np.uint8), generation=detector._generation,
                submitted_at=time.time(), queued_at=time.monotonic())


def test_waiting_streams_keep_their_place_across_timeouts():
    pool = vision._ModelPool(1)
    deadline = time.monotonic() + 5
    initial = pool.acquire(deadline, lambda: False)
    queued = [threading.Event() for _ in range(3)]
    order = []

    def wait(i):
        def cancelled():
            queued[i].set()
            return False

        net = pool.acquire(deadline, cancelled)
        order.append(i)
        pool.release(net)

    with ThreadPoolExecutor(max_workers=3) as workers:
        futures = []
        for index in range(3):
            futures.append(workers.submit(wait, index))
            assert queued[index].wait(1)
        time.sleep(.15)
        pool.release(initial)
        for future in futures:
            future.result(timeout=2)
    assert order == [0, 1, 2]


def test_pool_keys_reuse_only_the_network(model, monkeypatch):
    first = vision.AIVisionDetector(model)
    second = vision.AIVisionDetector(model)
    assert first._pool is second._pool and first._pool is not None
    other = vision.AIVisionDetector(vision.AIVisionConfig(enabled=True, model_path=model.model_path, input_size=320))
    assert other._pool is not first._pool
    assert vision.AIVisionDetector(model, model_factory=Mock())._pool is None
    loader = Mock(return_value=object())
    monkeypatch.setattr(vision, 'load_onnx_net', loader)
    for detector in (first, second):
        monkeypatch.setattr(detector, '_infer_with_net', lambda crop, net: [net])
        assert detector._infer_pooled(job(detector)) == [loader.return_value]
    loader.assert_called_once()
    first._tracks[1] = {'hits': 3}
    second.reset()
    assert not second._tracks and first._tracks[1]['hits'] == 3
    monkeypatch.delenv('ELEVATOR_AI_POOL_SIZE')
    assert vision.AIVisionDetector(model)._pool is None


def test_pool_discards_broken_network_and_invalid_jobs(model, monkeypatch):
    detector = vision.AIVisionDetector(model)
    monkeypatch.setattr(vision, 'load_onnx_net', Mock(return_value=object()))
    infer = Mock(side_effect=RuntimeError('bad inference'))
    monkeypatch.setattr(detector, '_infer_with_net', infer)
    with pytest.raises(RuntimeError):
        detector._infer_pooled(job(detector))
    assert list(detector._pool._available) == [None]
    stale = job(detector)
    stale['queued_at'] -= 10
    assert detector._infer_pooled(stale) is None
    assert detector._expired_jobs == 1
    old = job(detector)
    detector.reset()
    assert detector._infer_pooled(old) is None
    monkeypatch.setattr(vision, 'load_onnx_net', lambda *a, **kw: detector.reset() or object())
    assert detector._infer_pooled(job(detector)) is None
    assert len(detector._pool._available) == 1 and infer.call_count == 1


def test_between_inferences_roi_validation_does_not_copy(model, monkeypatch):
    detector = vision.AIVisionDetector(model)
    frame = np.ones((40, 40, 3), np.uint8)
    mask = np.ones((40, 40), np.uint8)
    roi = ROI(id='d', name='d', type='detection', x=2, y=2, width=30, height=30)
    monkeypatch.setattr(detector, '_ensure_worker', lambda: None)
    copy = Mock(wraps=detector._snapshot_roi)
    monkeypatch.setattr(detector, '_snapshot_roi', copy)
    assert detector.update(frame, roi, mask=mask, force=True)['submitted']
    frame.fill(0)
    assert detector._queue.get_nowait()['crop'].all()
    assert not detector.update(frame, roi, mask=mask)['submitted']
    mask.fill(0)
    assert detector.update(frame, roi, mask=mask)['status'] == 'skipped'
    assert detector.get_latest_result()['status'] == 'reset'
    assert copy.call_count == 1


@pytest.mark.parametrize('columns', [84, 85])
def test_batch_scores_match_scalar_boxes_classes_and_nms(columns):
    rng = np.random.default_rng(41)
    rows = rng.uniform(0, .2, (300, columns)).astype(np.float32)
    rows[:, :4] = [.5, .5, .25, .5]
    rows[::2, :4] *= 640
    if columns == 85:
        rows[:, 4] = .75
    offset = columns - 80
    rows[:4, offset] = [.35, .9, .85, .4]
    rows[4:8, offset + 1] = [.5, .7, .7, .6]
    rows[8, offset + 2] = .35
    if columns == 85:
        rows[8, 4] = 1
    detector = vision.AIVisionDetector()
    expected = []
    for cls in range(3):
        scores = [float(row[offset+cls]) * (float(row[4]) if offset == 5 else 1.)
                  for row in rows if int(np.argmax(row[offset:])) == cls]
        keep = cv2.dnn.NMSBoxes([[80, 40, 53, 80]] * len(scores), scores, .35, .45)
        for idx in np.asarray(keep).reshape(-1):
            expected.append((cls, round(scores[idx], 4), dict(x=80, y=40, width=53, height=80)))
    actual = detector._parse_yolo_output(rows.T[None], crop_shape=(160, 214), input_size=640)
    assert [(item['class_id'], item['confidence'], item['box']) for item in actual] == expected


def test_frame_history_shared_but_external_access_is_isolated():
    monitor = ElevatorMonitor(ElevatorConfig())
    frame = np.full((48, 48, 3), 90, np.uint8)
    monitor._handle_frame_success(frame)
    frozen = monitor._event_frame_history[-1]['frame']
    assert frozen is monitor._frame_history[-1]['frame'] and not frozen.flags.writeable
    frame.fill(1)
    monitor.get_latest_frame().fill(2)
    assert np.all(frozen == 90)


def test_closed_door_still_invalidates_changed_geometry(monkeypatch):
    frame = np.full((64, 64, 3), 90, np.uint8)
    roi = ROI(id='d', name='d', type='doorway', x=1, y=1, width=40, height=40)
    obstruction = DoorwayObstruction()
    obstruction.capture_empty([frame] * 4, roi)
    monkeypatch.setattr(obstruction, 'patch', Mock(side_effect=AssertionError('unexpected resize')))
    assert obstruction.update(frame, roi, is_open=False, delta=.5)['baseline_verified']
    roi.x += 1
    assert obstruction.update(frame, roi, is_open=False, delta=.5)['reason'] == 'baseline_geometry_changed'
    assert not obstruction.verified


def test_ncc_template_replaced_and_removed():
    door = AdaptiveDoorDetector()
    frame = np.arange(4096, dtype=np.uint8).reshape(64, 64)
    assert door.set_closed_reference(frame)
    assert door._compute_template_ncc(frame) == 1
    assert door.set_closed_reference(255 - frame)
    assert door._compute_template_ncc(frame) < .1
    door.set_roi(DoorROI(1, 1, 40, 40))
    assert door._compute_template_ncc(frame) is None
