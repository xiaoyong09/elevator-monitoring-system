"""Real local WebSocket upgrade, heartbeat and monitor protocol checks."""
from websockets.sync.client import connect


def check_websockets(http_base: str) -> dict:
    base = http_base.replace("http://", "ws://", 1).replace("https://", "wss://", 1)
    with connect(base + "/ws/alarms", open_timeout=5, close_timeout=2, proxy=None) as socket:
        socket.send("ping")
        if socket.recv(timeout=5) != "pong":
            raise RuntimeError("Alarm WebSocket did not respond to heartbeat")
    with connect(base + "/ws/monitor/pilot-selfcheck", open_timeout=5, close_timeout=2, proxy=None) as socket:
        socket.send('{"type":"subscribe"}')
        if not socket.ping().wait(timeout=5):
            raise RuntimeError("Monitor WebSocket did not respond to protocol heartbeat")
    return {"alarm_upgrade": 101, "alarm_text_heartbeat": "passed", "monitor_upgrade": 101}
