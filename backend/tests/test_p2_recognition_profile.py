from backend.models.elevator import Elevator
from backend.services.recognition_profile_service import RecognitionProfileService


def test_profile_recommends_conservative_threshold_change_from_labelled_false_positives():
    elevator = Elevator(id="e-1", name="E1")
    samples = [
        {"elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True},
        {"elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True},
        {"elevator_id": "e-1", "alarm_type": "door_block", "expected": True, "predicted": True},
    ]

    profile = RecognitionProfileService().recommend(elevator, samples)

    assert profile.status == "recommended"
    assert profile.recommended_config.suspect_threshold > elevator.config.suspect_threshold
    assert elevator.config.suspect_threshold == 90


def test_profile_apply_and_rollback_keep_a_config_snapshot():
    elevator = Elevator(id="e-1", name="E1")
    service = RecognitionProfileService()
    elevator.recognition_profile = service.recommend(
        elevator,
        [
            {"elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True},
            {"elevator_id": "e-1", "alarm_type": "trap", "expected": False, "predicted": True},
            {"elevator_id": "e-1", "alarm_type": "door_block", "expected": True, "predicted": True},
        ],
    )

    service.apply(elevator)
    changed = elevator.config.suspect_threshold
    service.rollback(elevator)

    assert changed > 90
    assert elevator.config.suspect_threshold == 90
    assert elevator.recognition_profile.status == "rolled_back"
