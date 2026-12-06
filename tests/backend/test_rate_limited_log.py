from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from backend.utils.rate_limited_log import RateLimitedPrinter  # noqa: E402


def test_rate_limited_printer_suppresses_repeated_messages_until_window_expires():
    now = 1_000.0
    messages = []
    printer = RateLimitedPrinter(now=lambda: now, print_fn=messages.append)

    printer.print("camera-error", "process frame failed", interval_seconds=10.0)
    printer.print("camera-error", "process frame failed", interval_seconds=10.0)
    printer.print("camera-error", "process frame failed", interval_seconds=10.0)

    assert messages == ["process frame failed"]

    now += 10.1
    printer.print("camera-error", "process frame failed", interval_seconds=10.0)

    assert messages == [
        "process frame failed",
        "process frame failed (suppressed 2 repeats)",
    ]


def test_rate_limited_printer_keeps_independent_keys_separate():
    messages = []
    printer = RateLimitedPrinter(now=lambda: 1_000.0, print_fn=messages.append)

    printer.print("monitor-1", "first", interval_seconds=10.0)
    printer.print("monitor-2", "second", interval_seconds=10.0)

    assert messages == ["first", "second"]
