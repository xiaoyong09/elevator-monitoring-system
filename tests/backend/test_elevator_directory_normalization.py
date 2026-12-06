from backend.models.elevator import Elevator
from backend.utils.elevator_directory import normalize_building_label


def test_normalize_building_label_converts_chinese_numbered_buildings():
    assert normalize_building_label("一栋") == "1栋"
    assert normalize_building_label("一号楼") == "1栋"
    assert normalize_building_label("二幢") == "2栋"
    assert normalize_building_label("十栋") == "10栋"
    assert normalize_building_label("十一栋") == "11栋"


def test_elevator_normalizes_building_on_create_and_serialize():
    elevator = Elevator(id="elevator-1", name="一栋1单元", building="一栋")

    assert elevator.building == "1栋"
    assert elevator.to_dict()["building"] == "1栋"


def test_elevator_can_normalize_mutated_building_before_save():
    elevator = Elevator(id="elevator-1", name="一栋1单元", building="1栋")
    elevator.building = "一号楼"

    elevator.normalize_directory_fields()

    assert elevator.building == "1栋"
