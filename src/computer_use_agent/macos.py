# Copyright 2026 Computer Use Agent contributors

"""Owned-child capabilities, isolated from the native Accessibility bridge."""

import asyncio
import threading
import time
from collections.abc import Callable
from contextvars import copy_context
from typing import Protocol
from uuid import uuid4

from computer_use_agent.execution import Reading, Session
from computer_use_agent.lifecycle import cleanup_step


class Child(Protocol):
    """Retained process handle, never reconstructed from a PID."""

    def poll(self) -> int | None:
        """Return the child exit status."""
        ...


class Native(Protocol):
    """Bound native capabilities for exactly one retained target."""

    def trusted(self) -> bool:
        """Check permission without prompting."""
        ...

    def matches(self) -> bool:
        """Revalidate the retained window and element."""
        ...

    def read_value(self) -> object:
        """Return a safely decoded checkbox value."""
        ...

    def settable(self) -> bool:
        """Check direct AXValue setter support."""
        ...

    def set_value(self, *, desired: bool) -> None:
        """Set once; every error after invocation has an unknown effect."""
        ...


class Selection:
    """Retain local consent and revoke it permanently on loss of identity."""

    def __init__(self, child: Child, native: Native, *, consent: bool) -> None:
        """Bind only a child owned by the trusted launcher."""
        self.child, self.native = child, native
        self.lock = threading.RLock()
        self._gate = threading.Lock()
        self.identity = str(uuid4())
        self._active = consent is True

    def allowed(self) -> bool:
        """Check local lifetime and permission without native element traversal."""
        with self._gate:
            if self._active and (
                self.child.poll() is not None or not self.native.trusted()
            ):
                self._active = False
            return self._active

    def revoke(self) -> None:
        """Permanently stop access to this selection."""
        with self._gate:
            self._active = False

    def valid(self) -> bool:
        """Check current membership under the native operation lock."""
        if not self.allowed():
            return False
        if not self.native.matches():
            self.revoke()
            return False
        return True


async def _worker(call: Callable[[], object]) -> object:
    step = cleanup_step()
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
                    step.fail()
                    raise asyncio.CancelledError from None
                break
        except Exception:
            step.fail()
            if cancelled:
                raise asyncio.CancelledError from None
            raise
    step.complete()
    if cancelled:
        raise asyncio.CancelledError
    return value


class ReadPort:
    """Independent read-only capability, without cached values."""

    def __init__(self, selection: Selection) -> None:
        """Bind the retained target."""
        self._selection = selection

    def _read(self) -> Reading | None:
        selected = self._selection
        if not selected.lock.acquire(blocking=False):
            return None
        try:
            if not selected.valid() or not selected.native.settable():
                return None
            value = selected.native.read_value()
            if type(value) is not bool:
                return None
            return Reading(selected.identity, value)
        finally:
            selected.lock.release()

    async def read(self) -> Reading | None:
        """Read anew outside the event loop."""
        task = asyncio.get_running_loop().run_in_executor(None, self._read)
        task.add_done_callback(_consume)
        value = await asyncio.shield(task)
        return value if isinstance(value, Reading) else None


class WritePort:
    """Direct setter capability with one invocation and conservative errors."""

    def __init__(self, selection: Selection) -> None:
        """Bind the retained target."""
        self._selection = selection

    def _write(self, identity: str, *, desired: bool) -> bool:
        selected = self._selection
        with selected.lock:
            if (
                type(desired) is not bool
                or identity != selected.identity
                or not selected.valid()
                or not selected.native.settable()
            ):
                return False
            selected.native.set_value(desired=desired)
            return True

    async def write(self, identity: str, *, desired: bool) -> bool:
        """Retain the native task until completion even after cancellation."""
        return await _worker(lambda: self._write(identity, desired=desired)) is True


class MacSession:
    """Compose independent ports with the existing platform-free Session."""

    def __init__(self, selection: Selection) -> None:
        """Create distinct reader/verifier objects sharing exact target identity."""
        self.reader = ReadPort(selection)
        self.verifier = ReadPort(selection)
        self.writer = WritePort(selection)
        self.session = Session(
            self.reader, self.verifier, self.writer, selection, time.monotonic
        )


def _consume[T](task: asyncio.Future[T]) -> None:
    """Consume late read failures while retained workers finish safely."""
    if not task.cancelled():
        task.exception()
