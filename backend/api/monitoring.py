"""
实时监控 WebSocket 路由。
"""

from typing import Dict, Set
import base64
import asyncio

import cv2
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..runtime_context import get_runtime_optional
from ..utils.rate_limited_log import RateLimitedPrinter


router = APIRouter(tags=["实时监控"])


class ConnectionManager:
    """WebSocket 连接管理器。"""

    def __init__(self):
        self.monitor_connections: Dict[str, Set[WebSocket]] = {}
        self.alarm_connections: Set[WebSocket] = set()

    async def connect_monitor(self, elevator_id: str, websocket: WebSocket):
        await websocket.accept()
        if elevator_id not in self.monitor_connections:
            self.monitor_connections[elevator_id] = set()
        self.monitor_connections[elevator_id].add(websocket)

    def disconnect_monitor(self, elevator_id: str, websocket: WebSocket):
        if elevator_id in self.monitor_connections:
            self.monitor_connections[elevator_id].discard(websocket)
            if not self.monitor_connections[elevator_id]:
                self.monitor_connections.pop(elevator_id, None)

    async def connect_alarm(self, websocket: WebSocket):
        await websocket.accept()
        self.alarm_connections.add(websocket)

    def disconnect_alarm(self, websocket: WebSocket):
        self.alarm_connections.discard(websocket)

    async def send_to_elevator(self, elevator_id: str, data: dict):
        if elevator_id not in self.monitor_connections:
            return

        dead_connections = set()
        for websocket in list(self.monitor_connections[elevator_id]):
            try:
                await asyncio.wait_for(websocket.send_json(data), timeout=2.0)
            except Exception:
                dead_connections.add(websocket)

        for websocket in dead_connections:
            self.disconnect_monitor(elevator_id, websocket)

    async def broadcast_alarm(self, data: dict):
        dead_connections = set()
        for websocket in list(self.alarm_connections):
            try:
                await asyncio.wait_for(websocket.send_json(data), timeout=2.0)
            except Exception:
                dead_connections.add(websocket)

        for websocket in dead_connections:
            self.alarm_connections.discard(websocket)

    def get_connection_count(self) -> int:
        return sum(len(connections) for connections in self.monitor_connections.values()) + len(self.alarm_connections)


manager = ConnectionManager()
websocket_log = RateLimitedPrinter()


def _resolve_elevator_service(target) -> object | None:
    runtime = get_runtime_optional(target)
    if runtime and runtime.elevator_service is not None:
        return runtime.elevator_service

    from .elevators import get_elevator_service

    return get_elevator_service(target)


@router.websocket("/ws/monitor/{elevator_id}")
async def monitor_websocket(websocket: WebSocket, elevator_id: str):
    """
    电梯实时监控 WebSocket。

    客户端发送:
    - type: subscribe
    - type: frame_request

    服务端推送:
    - type: status
    - type: stats
    - type: frame
    - type: alarm
    """

    service = _resolve_elevator_service(websocket)
    await manager.connect_monitor(elevator_id, websocket)

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "subscribe" and service:
                monitor = service.get_monitor(elevator_id)
                if monitor:
                    stats = monitor.get_latest_stats()
                    if stats:
                        await websocket.send_json({"type": "stats", "data": stats})

            elif msg_type == "frame_request" and service:
                monitor = service.get_monitor(elevator_id)
                if monitor:
                    frame = monitor.get_latest_frame()
                    if frame is not None:
                        _, buffer = cv2.imencode(".jpg", frame)
                        frame_base64 = base64.b64encode(buffer).decode()
                        await websocket.send_json({"type": "frame", "data": frame_base64})

    except WebSocketDisconnect:
        manager.disconnect_monitor(elevator_id, websocket)
    except Exception as exc:
        websocket_log.print(
            f"monitor:{elevator_id}:websocket_error",
            f"WebSocket error: {exc}",
            interval_seconds=30.0,
        )
        manager.disconnect_monitor(elevator_id, websocket)


@router.websocket("/ws/alarms")
async def alarm_websocket(websocket: WebSocket):
    """报警实时推送 WebSocket。"""

    await manager.connect_alarm(websocket)

    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")

    except WebSocketDisconnect:
        manager.disconnect_alarm(websocket)
    except Exception as exc:
        websocket_log.print(
            "alarms:websocket_error",
            f"Alarm WebSocket error: {exc}",
            interval_seconds=30.0,
        )
        manager.disconnect_alarm(websocket)


async def push_elevator_status(elevator_id: str, status: dict):
    """推送电梯状态。"""
    await manager.send_to_elevator(elevator_id, {"type": "status", "data": status})


async def push_alarm(alarm_data: dict):
    """推送报警。"""
    await manager.broadcast_alarm({"type": "new_alarm", "data": alarm_data})


async def push_stats(elevator_id: str, stats: dict):
    """推送统计信息。"""
    await manager.send_to_elevator(elevator_id, {"type": "stats", "data": stats})


def get_connection_info() -> dict:
    """获取当前连接信息。"""
    return {
        "total_connections": manager.get_connection_count(),
        "monitor_connections": {elevator_id: len(connections) for elevator_id, connections in manager.monitor_connections.items()},
        "alarm_connections": len(manager.alarm_connections),
    }
