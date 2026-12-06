import sys
from pathlib import Path

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import backend.main as main_module  # noqa: E402
from backend.runtime_context import RuntimeContext, bind_fallback_runtime, bind_runtime, get_fallback_runtime  # noqa: E402


def test_api_system_health_does_not_query_monitor_status():
    had_runtime = hasattr(main_module.app.state, "runtime")
    previous_runtime = getattr(main_module.app.state, "runtime", None)
    previous_fallback_runtime = get_fallback_runtime()

    class ExplodingElevatorService:
        def get_all_elevators(self):
            raise AssertionError("health probe must not inspect elevator status")

        def is_monitor_running(self, _elevator_id):
            raise AssertionError("health probe must not inspect monitor status")

    runtime = RuntimeContext(
        db_service=object(),
        alarm_service=object(),
        voice_service=object(),
        elevator_service=ExplodingElevatorService(),
    )

    try:
        bind_runtime(main_module.app, runtime)
        bind_fallback_runtime(runtime)
        client = TestClient(main_module.app)

        response = client.get("/api/system/health")

        assert response.status_code == 200
        payload = response.json()
        assert payload['status'] == 'healthy'
        assert payload['services'] == {
                "database": True,
                "alarm": True,
                "voice": True,
                "elevator": True,
        }
        assert isinstance(payload['database_diagnostics'], dict)
        assert payload.get('event_loop_lag_ms', 0) >= 0
    finally:
        if had_runtime:
            main_module.app.state.runtime = previous_runtime
        elif hasattr(main_module.app.state, "runtime"):
            delattr(main_module.app.state, "runtime")
        bind_fallback_runtime(previous_fallback_runtime)
