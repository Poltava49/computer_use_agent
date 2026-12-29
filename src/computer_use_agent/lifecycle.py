# Copyright 2026 Computer Use Agent contributors
"""Retain one CLI task through shutdown without interrupting its cleanup."""

import asyncio
import signal
import threading
from collections.abc import Callable, Coroutine
from contextvars import ContextVar
from typing import Any

from computer_use_agent.cleanup_state import (
    CleanupError,
    CleanupLedger,
    cleanup_scope,
    cleanup_step,
    cleanup_tracking,
)

__all__ = [
    "CleanupError",
    "ShutdownError",
    "cleanup_scope",
    "cleanup_step",
    "stop_event",
    "supervise",
]

_STOP: ContextVar[threading.Event | None] = ContextVar("cli_stop", default=None)


class ShutdownError(Exception):
    """Indicate a drained SIGTERM shutdown at the local CLI boundary."""


def stop_event() -> threading.Event | None:
    """Return this CLI's local stop signal, including in retained workers."""
    return _STOP.get()


async def _drain(task: asyncio.Task[None], request_stop: Callable[[], None]) -> bool:
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
            request_stop()
    return cancelled


def _raise_after_operation_error(cleanup: CleanupLedger, *, terminated: bool) -> None:
    if terminated and cleanup.status() == "success":
        raise ShutdownError from None


async def supervise(operation: Coroutine[Any, Any, None]) -> None:
    """Drain the owned operation once after signal or repeated cancellation."""
    loop = asyncio.get_running_loop()
    stop = threading.Event()
    token = _STOP.set(stop)
    task: asyncio.Task[None]
    previous = signal.getsignal(signal.SIGTERM)
    stopping = False
    terminated = False
    cancelled = False
    installed = False

    def request_stop() -> None:
        nonlocal stopping
        stop.set()
        if not stopping:
            stopping = True
            task.cancel()

    def terminate() -> None:
        nonlocal terminated
        terminated = True
        request_stop()

    with cleanup_tracking() as cleanup:
        try:
            loop.add_signal_handler(signal.SIGTERM, terminate)
            installed = True
            task = asyncio.create_task(operation)
            try:
                cancelled = await _drain(task, request_stop)
                task.result()
            except asyncio.CancelledError:
                cancelled = True
            except Exception:
                _raise_after_operation_error(cleanup, terminated=terminated)
                raise
            if terminated:
                cleanup.require_shutdown()
                raise ShutdownError from None
            if cancelled:
                raise asyncio.CancelledError
        finally:
            if not installed:
                operation.close()
            if installed:
                loop.remove_signal_handler(signal.SIGTERM)
                signal.signal(signal.SIGTERM, previous)
            _STOP.reset(token)
