import time
from dataclasses import dataclass
from typing import Callable, Dict


@dataclass
class _LogWindow:
    last_printed_at: float
    suppressed_count: int = 0


class RateLimitedPrinter:
    """Small print wrapper for noisy runtime loops."""

    def __init__(
        self,
        *,
        now: Callable[[], float] = time.monotonic,
        print_fn: Callable[[str], None] = print,
    ):
        self._now = now
        self._print_fn = print_fn
        self._windows: Dict[str, _LogWindow] = {}

    def print(self, key: str, message: str, *, interval_seconds: float = 30.0) -> None:
        now = self._now()
        window = self._windows.get(key)
        if window is None:
            self._windows[key] = _LogWindow(last_printed_at=now)
            self._print_fn(message)
            return

        if now - window.last_printed_at < interval_seconds:
            window.suppressed_count += 1
            return

        suffix = ""
        if window.suppressed_count:
            suffix = f" (suppressed {window.suppressed_count} repeats)"
        window.last_printed_at = now
        window.suppressed_count = 0
        self._print_fn(f"{message}{suffix}")
