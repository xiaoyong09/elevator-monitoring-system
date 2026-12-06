from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.core.elevator_monitor import ElevatorMonitor, ElevatorConfig  # noqa: E402


def test_target_fps_by_state_and_motion():
    monitor = ElevatorMonitor(ElevatorConfig())
    assert monitor._get_target_fps("RUNNING", 0.1) == 8
    assert monitor._get_target_fps("OPEN", 0.1) == 8
    assert monitor._get_target_fps("IDLE", 0.1) == 2
    assert monitor._get_target_fps("IDLE", 0.5) == 4
    assert monitor._get_target_fps("UNKNOWN", 0.9) == 2


def test_recommended_defaults_for_scaled_rollout():
    config = ElevatorConfig()

    assert config.flow_threshold == 0.5
    assert config.process_interval == 0.1
    assert config.frame_skip == 0
