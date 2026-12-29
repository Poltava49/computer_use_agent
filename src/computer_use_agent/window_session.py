# Copyright 2026 Computer Use Agent contributors
"""Bounded readonly session retaining native workers until real completion."""

import asyncio
import threading
import time
from collections.abc import Callable
from typing import Never, Protocol

from computer_use_agent.lifecycle import cleanup_step
from computer_use_agent.window_contracts import (
    NativeTree,
    WindowReadError,
    WindowSnapshot,
)

_DEADLINE = 5.0
_TTL = 10.0


def _error(reason: str) -> Never:
    raise WindowReadError(reason) from None


class WindowReader(Protocol):
    """Only structural reading and releasing retained capabilities."""

    def read(self) -> NativeTree:
        """Read the selected window anew."""
        ...

    def close(self) -> None:
        """Release retained native resources."""
        ...


class WindowSession:
    """Publish current snapshots without abandoning in-flight native calls."""

    def __init__(
        self, reader: WindowReader, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Bind a reader, a monotonic clock and one native operation lane."""
        self._reader, self._clock = reader, clock
        self._future: asyncio.Future[NativeTree] | None = None
        self._closing: asyncio.Future[None] | None = None
        self._closed = False
        self._generation = 0
        self._snapshot: WindowSnapshot | None = None
        self._expires = 0.0
        self._done = threading.Event()
        self._done.set()

    @property
    def current_snapshot(self) -> WindowSnapshot | None:
        """Return only a live local cache, never an action capability."""
        if self._closed or self._clock() >= self._expires:
            self._snapshot = None
        return self._snapshot

    def _read(self) -> NativeTree:
        try:
            return self._reader.read()
        finally:
            self._done.set()

    async def observe(self) -> dict[str, object]:
        """Read outside the event loop; cancellation never publishes late data."""
        self._snapshot = None
        self._generation += 1
        generation = self._generation
        if self._closed:
            _error("closed")
        if self._future is not None and not self._future.done():
            _error("busy")
        self._done.clear()
        try:
            self._future = asyncio.get_running_loop().run_in_executor(None, self._read)
        except Exception:  # noqa: BLE001 -- failed submission must not strand cleanup.
            self._done.set()
            _error("internal_error")
        self._future.add_done_callback(_consume)
        try:
            async with asyncio.timeout(_DEADLINE):
                tree = await asyncio.shield(self._future)
            if self._closed:
                _error("closed")
            if generation != self._generation:
                _error("busy")
            snapshot = WindowSnapshot.from_tree(tree)
            result = snapshot.to_dict()
        except TimeoutError:
            _error("timeout")
        except WindowReadError:
            raise
        except ValueError:
            _error("unsupported")
        except Exception:  # noqa: BLE001 -- sanitize all native errors before public boundary.
            _error("internal_error")
        self._snapshot = snapshot
        self._expires = self._clock() + _TTL
        return result

    def _close_reader(self) -> None:
        self._done.wait()
        self._reader.close()

    async def close(self) -> None:
        """Revoke immediately and finish cleanup despite repeated cancellation."""
        step = cleanup_step()
        self._closed = True
        self._snapshot = None
        if self._closing is None:
            self._closing = asyncio.get_running_loop().run_in_executor(
                None, self._close_reader
            )
        cancelled = False
        while True:
            try:
                await asyncio.shield(self._closing)
                break
            except asyncio.CancelledError:
                cancelled = True
            except Exception:  # noqa: BLE001 -- sanitize all native errors before public boundary.
                step.fail()
                if cancelled:
                    raise asyncio.CancelledError from None
                _error("internal_error")
        step.complete()
        if cancelled:
            raise asyncio.CancelledError


def _consume(future: asyncio.Future[NativeTree]) -> None:
    if not future.cancelled():
        future.exception()
