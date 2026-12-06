import asyncio
from pathlib import Path
import sys
import threading


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.runtime_context import schedule_async_callback  # noqa: E402


def test_schedule_async_callback_runs_coroutine_on_target_loop_from_background_thread():
    loop = asyncio.new_event_loop()
    completed = threading.Event()
    observed = {}

    def run_loop():
        asyncio.set_event_loop(loop)
        loop.run_forever()

    loop_thread = threading.Thread(target=run_loop, daemon=True)
    loop_thread.start()

    try:
        async def record(value: str):
            observed["value"] = value
            observed["thread_id"] = threading.get_ident()
            completed.set()

        worker = threading.Thread(
            target=lambda: observed.setdefault("scheduled", schedule_async_callback(loop, record, "stats")),
            daemon=True,
        )
        worker.start()
        worker.join(timeout=2)

        assert completed.wait(2) is True
        assert observed["scheduled"] is True
        assert observed["value"] == "stats"
        assert observed["thread_id"] == loop_thread.ident
    finally:
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(timeout=2)
        loop.close()
