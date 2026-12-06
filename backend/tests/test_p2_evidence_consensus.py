from unittest.mock import patch

import numpy as np

from backend.core.elevator_monitor import ElevatorConfig, ElevatorMonitor
from backend.core.evidence_consensus import EvidenceConsensus, EvidenceConsensusConfig


def test_temporal_consensus_requires_sustained_positive_evidence():
    consensus = EvidenceConsensus(EvidenceConsensusConfig(short_window_seconds=3, review_window_seconds=6))
    for instant, expected in ((100, "observing"), (102, "reviewing"), (104, "reviewing"), (106, "confirmed")):
        person = {"state": "person", "source": "ai_model", "ai": {
            "status": "inferred", "submitted_at": instant, "updated_at": instant,
        }}
        with patch("backend.core.evidence_consensus.time.time", return_value=instant):
            assert consensus.update(person)["state"] == expected


def test_invalid_evidence_clears_consensus_instead_of_promoting_people():
    consensus = EvidenceConsensus()
    consensus.update({"state": "person"})
    result = consensus.update({"state": "person"}, evidence_valid=False)

    assert result["state"] == "unavailable"
    assert result["confirmed"] is False


def test_scene_health_blocks_blackout_and_marks_low_light_degraded():
    monitor = ElevatorMonitor(ElevatorConfig())

    blackout = np.zeros((24, 24, 3), dtype=np.uint8)
    assert monitor._assess_scene_health(blackout)["level"] == "degraded"
    monitor._is_running = True
    assert monitor._assess_scene_health(blackout)["level"] == "unavailable"
    monitor._is_running = False
    low_light = np.full((24, 24, 3), 10, dtype=np.uint8)
    low_light[0, 0] = 40
    assert monitor._assess_scene_health(low_light)["level"] == "degraded"
