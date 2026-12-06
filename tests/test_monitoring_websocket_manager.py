import asyncio
import importlib.util
import sys
import types
from pathlib import Path

sys.modules.setdefault("cv2", types.SimpleNamespace())


MONITORING_PATH = Path(__file__).resolve().parents[1] / "backend" / "api" / "monitoring.py"
spec = importlib.util.spec_from_file_location(
    "backend.api.monitoring_under_test",
    MONITORING_PATH,
)
monitoring = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitoring)
ConnectionManager = monitoring.ConnectionManager


class MutatingAlarmSocket:
    def __init__(self, on_send=None):
        self.on_send = on_send
        self.messages = []

    async def send_json(self, data):
        self.messages.append(data)
        if self.on_send:
            self.on_send()


def test_broadcast_alarm_tolerates_disconnect_during_send():
    async def run():
        manager = ConnectionManager()
        disconnecting_socket = MutatingAlarmSocket()
        sending_socket = MutatingAlarmSocket(
            on_send=lambda: manager.disconnect_alarm(disconnecting_socket)
        )
        manager.alarm_connections.update({sending_socket, disconnecting_socket})

        await manager.broadcast_alarm({"type": "new_alarm", "data": {"id": "alarm-1"}})

        assert sending_socket in manager.alarm_connections
        assert disconnecting_socket not in manager.alarm_connections

    asyncio.run(run())
