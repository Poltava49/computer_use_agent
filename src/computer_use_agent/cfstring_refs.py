# Copyright 2026 Computer Use Agent contributors

"""Internal backend-minted ownership and thread-confined borrowed leases."""

import ctypes
from _thread import RLock
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import get_ident
from typing import TYPE_CHECKING

from computer_use_agent.cfstring_units import fail

if TYPE_CHECKING:
    from computer_use_agent.cfstring_ffi import CFStringAPI

_TYPE_ID_MAX = (1 << (ctypes.sizeof(ctypes.c_ulong) * 8)) - 1
_POINTER_MAX = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1


def _call[T](action: Callable[[], T]) -> T:
    try:
        return action()
    except Exception:  # noqa: BLE001
        fail("native_error")


class OwnedCFString:
    """Own exactly one backend-minted Create/Copy +1; no raw adoption API."""

    _backend: "_Backend"
    _reference: int
    _lock: RLock
    _leases: int
    _state: str

    def __init__(self) -> None:
        """Reject direct construction; only the internal backend can mint refs."""
        fail("invalid_reference")

    def __repr__(self) -> str:
        """Hide both the native address and contents."""
        return "OwnedCFString()"

    @contextmanager
    def borrow(self) -> Iterator["BorrowedCFRef"]:
        """Hold ownership and mutation lock; nested same-thread borrows work."""
        with self._lock:
            self._open()
            self._leases += 1
            try:
                try:
                    view = object.__new__(BorrowedCFRef)
                    view._owner, view._thread, view._active = self, get_ident(), True
                except Exception:  # noqa: BLE001
                    fail("native_error")
                try:
                    yield view
                finally:
                    view._active = False
            finally:
                self._leases -= 1

    def _open(self) -> None:
        if self._state == "closing":
            fail("busy")
        if self._state != "open":
            fail("closed")

    def close(self) -> None:
        """One release attempt; failure is irreversible and cannot be retried."""
        with self._lock:
            if self._state == "closed":
                return
            if self._state == "failed":
                fail("cleanup_failed")
            if self._state == "closing" or self._leases:
                fail("busy")
            self._state = "closing"
            try:
                self._backend.api.release(self._reference)
            except BaseException as error:
                # Preserve control-flow interrupts but never retry an uncertain release.
                self._state = "failed"
                if isinstance(error, Exception):
                    fail("cleanup_failed")
                raise
            self._state = "closed"


# These co-located wrappers/backend intentionally collaborate through private fields.
# No public native-address accessor is exposed to satisfy a lint rule.
class BorrowedCFRef:
    """An active view confined to its owner lease, backend and thread."""

    _owner: OwnedCFString
    _thread: int
    _active: bool

    def __init__(self) -> None:
        """Reject direct construction without an owner-minted lease."""
        fail("invalid_reference")

    def __repr__(self) -> str:
        """Never expose pointer or application content."""
        return "BorrowedCFRef()"

    def _address(self, backend: "_Backend") -> int:
        if (
            not self._active
            or self._thread != get_ident()
            or self._owner._backend is not backend  # noqa: SLF001
        ):
            fail("invalid_reference")
        self._owner._open()  # noqa: SLF001
        return self._owner._reference  # noqa: SLF001


class _Backend:
    def __init__(self, api: "CFStringAPI") -> None:
        self.api = api

    def _created(self, result: object) -> OwnedCFString:
        if result is None or (type(result) is int and result == 0):
            fail("native_error")
        if type(result) is not int or not 0 < result <= _POINTER_MAX:
            fail("invalid_reference")
        try:
            owner = object.__new__(OwnedCFString)
            owner._backend, owner._reference = self, result
            owner._lock, owner._leases, owner._state = RLock(), 0, "open"
        except BaseException as error:
            # A valid Create/Copy +1 is protected even while the wrapper is allocated.
            try:
                self.api.release(result)
            except Exception:  # noqa: BLE001
                fail("cleanup_failed")
            if isinstance(error, Exception):
                fail("native_error")
            raise
        return owner

    def create(self, units: tuple[int, ...]) -> OwnedCFString:
        return self._created(_call(lambda: self.api.create(units)))

    def copy(self, source: BorrowedCFRef) -> OwnedCFString:
        reference = self.address(source)
        self.check(source)
        return self._created(_call(lambda: self.api.copy(reference)))

    def address(self, source: BorrowedCFRef) -> int:
        if type(source) is not BorrowedCFRef:
            fail("invalid_reference")
        return source._address(self)  # noqa: SLF001

    def check(self, source: BorrowedCFRef) -> None:
        reference = self.address(source)
        actual = _call(lambda: self.api.type_id(reference))
        expected = _call(self.api.string_type_id)
        if (
            type(actual) is not int
            or type(expected) is not int
            or not 0 < actual <= _TYPE_ID_MAX
            or not 0 < expected <= _TYPE_ID_MAX
        ):
            fail("native_error")
        if actual != expected:
            fail("wrong_type")

    def length(self, source: BorrowedCFRef) -> object:
        reference = self.address(source)
        return _call(lambda: self.api.length(reference))

    def characters(
        self,
        source: BorrowedCFRef,
        length: int,
        buffer: ctypes.Array[ctypes.c_ushort],
    ) -> None:
        reference = self.address(source)
        _call(lambda: self.api.characters(reference, length, buffer))
