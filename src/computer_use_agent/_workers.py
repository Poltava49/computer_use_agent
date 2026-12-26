# Copyright 2026 Computer Use Agent contributors

"""Retain background operations through cancellation and collect late errors."""

import asyncio
from collections.abc import Callable
from contextvars import copy_context


async def _worker(call: Callable[[], object]) -> object:
    # The retained worker must outlive even repeated direct cancellation.
    task = asyncio.get_running_loop().run_in_executor(None, copy_context().run, call)
    cancelled = False
    while True:
        try:
            value = await asyncio.shield(task)
            break
        except asyncio.CancelledError:
            cancelled = True
            if task.done():
                try:
                    value = task.result()
                except Exception:  # noqa: BLE001 -- cancellation owns terminal outcome.
                    raise asyncio.CancelledError from None
                break
        except Exception:
            if cancelled:
                raise asyncio.CancelledError from None
            raise
    if cancelled:
        raise asyncio.CancelledError
    return value


def _consume[T](task: asyncio.Future[T]) -> None:
    """Consume late read failures while retained workers finish safely."""
    if not task.cancelled():
        task.exception()
