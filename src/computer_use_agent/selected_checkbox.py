# Copyright 2026 Computer Use Agent contributors

"""Capabilities for one selected external checkbox, without process ownership."""

import asyncio
import threading
import time
from typing import Protocol
from uuid import uuid4

from computer_use_agent.execution import Reading, Session, TargetChangedError
from computer_use_agent.macos import _worker


class Native(Protocol):
    """Bound native capabilities for exactly one retained target."""

    def trusted(self) -> bool:
        """Check permission without prompting."""
        ...

    def matches(self) -> bool:
        """Return False if unsupported; raise TargetChangedError if identity is lost."""
        ...

    def read_value(self) -> object:
        """Return a safely decoded checkbox value."""
        ...

    def settable(self) -> bool:
        """Check direct AXValue setter support."""
        ...

    def close(self) -> None:
        """Release native references without terminating the process."""
        ...

    def set_value(self, *, desired: bool) -> None:
        """Set once; every error after invocation has an unknown effect."""
        ...


class SelectedCheckboxSelection:
    """Retain local consent and revoke it permanently on loss of identity."""

    def __init__(self, native: Native, *, consent: bool) -> None:
        """Bind the exact external target without owning its process."""
        self.native = native
        self._closed = False
        self.lock = threading.RLock()
        self._gate = threading.Lock()
        self.identity = str(uuid4())
        self._active = consent is True

    def allowed(self) -> bool:
        """Check local lifetime and permission without native element traversal."""
        with self._gate:
            if self._active:
                try:
                    self._active = self.native.trusted() is True
                except Exception:  # noqa: BLE001 -- permission errors revoke access.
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
        try:
            return self.native.matches() is True
        except TargetChangedError:
            self.revoke()
            raise

    def close(self) -> None:
        """Revoke before draining operations and release references once."""
        self.revoke()
        with self.lock:
            if not self._closed:
                self._closed = True
                self.native.close()


class ReadPort:
    """Independent read-only capability, without cached values."""

    def __init__(self, selection: SelectedCheckboxSelection) -> None:
        """Bind the retained target."""
        self._selection = selection

    def _read(self) -> Reading | None:
        selected = self._selection
        if not selected.lock.acquire(blocking=False):
            return None
        try:
            try:
                if not selected.valid() or not selected.native.settable():
                    return None
                value = selected.native.read_value()
            except TargetChangedError:
                selected.revoke()
                raise
            except OSError:
                raise
            except Exception:  # noqa: BLE001 -- sanitize the native read boundary.
                message = "unknown"
                raise OSError(message) from None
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

    def __init__(self, selection: SelectedCheckboxSelection) -> None:
        """Bind the retained target."""
        self._selection = selection

    def _write(self, identity: str, *, desired: bool) -> bool:
        selected = self._selection
        with selected.lock:
            try:
                if (
                    type(desired) is not bool
                    or identity != selected.identity
                    or not selected.valid()
                    or not selected.native.settable()
                ):
                    return False
                try:
                    selected.native.set_value(desired=desired)
                except TargetChangedError:
                    raise
                except Exception:  # noqa: BLE001 -- every setter error has unknown effect.
                    message = "unknown"
                    raise OSError(message) from None
            except TargetChangedError:
                selected.revoke()
                raise
            except OSError:
                raise
            except Exception:  # noqa: BLE001 -- pending writer errors have unknown effect.
                message = "unknown"
                raise OSError(message) from None
            return True

    async def write(self, identity: str, *, desired: bool) -> bool:
        """Retain the native task until completion even after cancellation."""
        return await _worker(lambda: self._write(identity, desired=desired)) is True


class SelectedCheckboxSession:
    """Compose independent ports with the existing platform-free Session."""

    def __init__(self, selection: SelectedCheckboxSelection) -> None:
        """Create distinct reader/verifier objects sharing exact target identity."""
        self._selection = selection
        self.reader = ReadPort(selection)
        self.verifier = ReadPort(selection)
        self.writer = WritePort(selection)
        self.session = Session(
            self.reader, self.verifier, self.writer, selection, time.monotonic
        )

    async def close(self) -> None:
        """Revoke immediately and retain cleanup through repeated cancellation."""
        self._selection.revoke()
        await _worker(self._selection.close)


def _consume[T](task: asyncio.Future[T]) -> None:
    """Consume late read failures while retained workers finish safely."""
    if not task.cancelled():
        task.exception()
