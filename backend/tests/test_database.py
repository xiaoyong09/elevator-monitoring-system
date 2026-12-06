"""DatabaseService 单元测试"""

import os
import tempfile

import pytest

from backend.models.assignee import Assignee
from backend.models.elevator import Elevator, ElevatorStateEnum
from backend.services.database import DatabaseService


@pytest.fixture
def db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    service = DatabaseService(db_path=path)
    yield service
    service._connect().close()
    try:
        os.remove(path)
    except OSError:
        pass


def test_create_and_get_assignee(db):
    """创建并查询责任人"""
    assignee = db.create_assignee(
        name="张三",
        phone="13800138000",
        wechat_openid="wx_openid_123",
        notes="测试责任人",
    )

    assert assignee.id is not None
    assert assignee.name == "张三"

    fetched = db.get_assignee(assignee.id)
    assert fetched is not None
    assert fetched.name == "张三"
    assert fetched.phone == "13800138000"
    assert fetched.is_active is True


def test_assignee_active_filter(db):
    """按激活状态过滤责任人"""
    active = db.create_assignee(name="李四", is_active=True)
    inactive = db.create_assignee(name="王五", is_active=False)

    all_assignees = db.get_assignees(active_only=False)
    active_only = db.get_assignees(active_only=True)

    assert len(all_assignees) == 2
    assert len(active_only) == 1
    assert active_only[0].id == active.id


def test_save_and_get_elevator(db):
    """保存并查询电梯"""
    elevator = Elevator(
        id="test-elevator-1",
        name="1 号楼电梯",
        location="1 号楼大堂",
        building="1号楼",
        floor="1F",
        camera_ip="192.168.1.100",
        rtsp_url="rtsp://192.168.1.100/stream",
    )
    db.save_elevator(elevator)

    fetched = db.get_elevator("test-elevator-1")
    assert fetched is not None
    assert fetched.name == "1 号楼电梯"
    assert fetched.state == ElevatorStateEnum.OFFLINE


def test_update_elevator_state(db):
    """更新电梯状态"""
    elevator = Elevator(id="test-elevator-2", name="2 号楼电梯")
    db.save_elevator(elevator)

    updated = db.update_elevator_state("test-elevator-2", ElevatorStateEnum.ONLINE)
    assert updated is True

    fetched = db.get_elevator("test-elevator-2")
    assert fetched.state == ElevatorStateEnum.ONLINE


def test_delete_elevator_soft_delete(db):
    """删除电梯为软删除"""
    elevator = Elevator(id="test-elevator-3", name="3 号楼电梯")
    db.save_elevator(elevator)

    deleted = db.delete_elevator("test-elevator-3")
    assert deleted is True

    active = db.get_all_elevators(active_only=True)
    assert len(active) == 0

    all_elevators = db.get_all_elevators(active_only=False)
    assert len(all_elevators) == 1
    assert all_elevators[0].is_active is False


def test_get_nonexistent_elevator(db):
    """查询不存在的电梯返回 None"""
    assert db.get_elevator("not-exist") is None
