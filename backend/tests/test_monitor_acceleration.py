from copy import deepcopy
from unittest.mock import Mock

import numpy as np
import pytest

from backend.core import ai_vision_detector as vision
from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.api import elevators
from scripts.compare_monitor_replays import compare


@pytest.fixture
def accelerated(tmp_path, monkeypatch):
    path = tmp_path / 'fake.onnx'
    path.touch()
    monkeypatch.setenv('ELEVATOR_AI_POOL_SIZE', '1')
    monkeypatch.setenv('ELEVATOR_AI_RUNTIME', 'directml')
    return vision.AIVisionDetector(vision.AIVisionConfig(enabled=True, model_path=str(path), input_size=640))


def test_runtime_separates_pools_and_falls_back_once(accelerated, monkeypatch):
    monkeypatch.setenv('ELEVATOR_AI_RUNTIME', 'opencv')
    assert vision.AIVisionDetector(accelerated.config)._pool is not accelerated._pool
    fail = Mock(side_effect=ImportError('missing provider'))
    monkeypatch.setattr(vision.PersonSession, '__init__', fail)
    monkeypatch.setattr(vision, 'load_onnx_net', Mock(return_value=object()))
    monkeypatch.setattr(accelerated, '_infer_with_net', Mock(return_value=[]))
    accelerated.warmup_pool()
    accelerated.warmup_pool()
    assert fail.call_count == 1
    status = accelerated.get_status()
    assert status['runtime_active'] == 'opencv' and status['runtime_fallback'] == 'load:ImportError'
    assert status['completed_jobs'] == 0 and not accelerated._tracks


def test_failure_recomputes_both_views_from_original_image(accelerated, monkeypatch):
    session = object.__new__(vision.PersonSession)
    session.runtime = 'directml'
    cpu = object()
    monkeypatch.setattr(vision, 'load_onnx_net', Mock(return_value=cpu))
    infer = Mock(side_effect=[RuntimeError('device closed'), [{'class_id': 0}]])
    monkeypatch.setattr(accelerated, '_infer_with_net', infer)
    frame = np.zeros((120, 160, 3), np.uint8)
    net, detections = accelerated._run_views(frame, session)
    assert net is cpu and detections == [{'class_id': 0}]
    assert all(call.args[0] is frame for call in infer.call_args_list)
    assert accelerated.get_status()['runtime_fallback'] == 'inference:RuntimeError'


def test_preview_cache_is_per_device_frame_and_size(monkeypatch):
    encode = Mock(wraps=elevators._encode_jpeg_frame)
    monkeypatch.setattr(elevators, '_encode_jpeg_frame', encode)
    first, second = (ElevatorMonitor(ElevatorConfig()) for _ in range(2))
    frame = np.full((80, 100, 3), 55, np.uint8)
    first._handle_frame_success(frame)
    second._handle_frame_success(255-frame)

    def sample(monitor, width=80):
        image, marker = monitor.preview_sample()
        return elevators._encode_preview(monitor, marker, image, max_width=width, quality=70)[0]

    assert sample(first) is sample(first)
    assert not np.array_equal(sample(first), sample(second))
    sample(first, 50)
    first._handle_frame_success(frame)
    sample(first, 50)
    assert encode.call_count == 4


def test_replay_comparison_rejects_missed_alarms_and_timing_changes():
    baseline = dict(video='clip', roi_config='roi', sample_count=1, sample_seconds=.125,
                    observations=[dict(video_seconds=0, occupancy=dict(confidence=.65), state=dict(trap_timer=90))],
                    alarms=[dict(type='suspected_trap', video_seconds=90)])
    new = deepcopy(baseline)
    new['observations'][0]['occupancy']['confidence'] = .6501
    assert compare(baseline, new)['passed']
    new['alarms'].clear()
    assert not compare(baseline, new)['passed']
    new['observations'][0]['state']['trap_timer'] = 0
    assert compare(baseline, new)['changed_samples'] == 1
    new['observations'][0]['video_seconds'] = .125
    with pytest.raises(ValueError):
        compare(baseline, new)


def test_config_runtime_auto_resolves_directml_and_pool_without_env(tmp_path, monkeypatch):
    monkeypatch.delenv('ELEVATOR_AI_RUNTIME', raising=False)
    monkeypatch.delenv('ELEVATOR_AI_POOL_SIZE', raising=False)
    model_path = tmp_path / 'yolov8n.onnx'
    model_path.touch()

    monkeypatch.setattr(
        vision,
        'detect_accelerator_capabilities',
        lambda: {
            'onnxruntime_installed': True,
            'available_providers': ['DmlExecutionProvider', 'CPUExecutionProvider'],
            'recommended_provider': 'DmlExecutionProvider',
            'hardware_accelerated': True,
        },
    )
    runtime, pool_size = vision.resolve_ai_runtime_and_pool(
        vision.AIVisionConfig(enabled=True, model_path=str(model_path), input_size=640, runtime='auto', pool_size=0)
    )
    assert runtime == 'directml'
    assert pool_size == 1

    detector = vision.AIVisionDetector(
        vision.AIVisionConfig(enabled=True, model_path=str(model_path), input_size=640, runtime='auto', pool_size=0)
    )
    assert detector._pool is not None
    assert detector._pool.runtime == 'directml'
    assert detector._pool.maxsize == 1

    monkeypatch.setenv('ELEVATOR_AI_RUNTIME', 'opencv')
    monkeypatch.setenv('ELEVATOR_AI_POOL_SIZE', '3')
    env_runtime, env_pool = vision.resolve_ai_runtime_and_pool(
        vision.AIVisionConfig(enabled=True, model_path=str(model_path), input_size=640, runtime='directml', pool_size=1)
    )
    assert env_runtime == 'opencv'
    assert env_pool == 3
