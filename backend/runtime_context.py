from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket


@dataclass
class RuntimeContext:
    system_config: object | None = None
    db_service: object | None = None
    alarm_service: object | None = None
    voice_service: object | None = None
    elevator_service: object | None = None
    runtime_root: Path | None = None
    resource_root: Path | None = None
    config_path: Path | None = None
    frontend_dist: Path | None = None
    work_order_service: object | None = None
    elevator_lifecycle_service: object | None = None
    voice_lab: object | None = None
    project_notifications: object | None = None


_fallback_runtime: RuntimeContext | None = None


def bind_runtime(app: FastAPI, runtime: RuntimeContext) -> RuntimeContext:
    app.state.runtime = runtime
    return runtime


def bind_fallback_runtime(runtime: RuntimeContext | None) -> RuntimeContext | None:
    global _fallback_runtime
    _fallback_runtime = runtime
    return _fallback_runtime


def get_fallback_runtime() -> RuntimeContext | None:
    return _fallback_runtime


def set_runtime_component(name: str, value: object | None) -> RuntimeContext:
    global _fallback_runtime
    if _fallback_runtime is None:
        _fallback_runtime = RuntimeContext()
    setattr(_fallback_runtime, name, value)
    return _fallback_runtime


def get_runtime_optional(target: Request | WebSocket | FastAPI | Any) -> RuntimeContext | None:
    if target is None:
        return _fallback_runtime

    app = getattr(target, "app", target)
    state = getattr(app, "state", None)
    return getattr(state, "runtime", None) or _fallback_runtime


def get_runtime(request: Request) -> RuntimeContext:
    runtime = get_runtime_optional(request)
    if runtime is None:
        raise RuntimeError("runtime context is not bound on app.state")
    return runtime


def _drain_scheduled_task_result(task: asyncio.Task):
    try:
        task.result()
    except asyncio.CancelledError:
        return
    except Exception as exc:
        print(f"Async callback error: {exc}")


def schedule_async_callback(
    loop: asyncio.AbstractEventLoop | None,
    coroutine_factory: Callable[..., Awaitable[Any]],
    *args: Any,
    **kwargs: Any,
) -> bool:
    if loop is None or loop.is_closed():
        return False

    def _schedule():
        if loop.is_closed():
            return
        try:
            task = loop.create_task(coroutine_factory(*args, **kwargs))
            task.add_done_callback(_drain_scheduled_task_result)
        except Exception as exc:
            print(f"Async callback dispatch error: {exc}")

    try:
        loop.call_soon_threadsafe(_schedule)
    except RuntimeError:
        return False

    return True
