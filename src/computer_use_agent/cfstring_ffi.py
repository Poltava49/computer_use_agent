# Copyright 2026 Computer Use Agent contributors

"""Public CoreFoundation ABI declarations with an explicit lazy native factory."""

import ctypes
import sys
from typing import Protocol, cast

from computer_use_agent.cfstring_units import fail

CFIndex = ctypes.c_long
CFTypeID = ctypes.c_ulong
UniChar = ctypes.c_ushort
_WORD_BYTES = 8
_UNIT_BYTES = 2
_RANGE_BYTES = 16


class CFRange(ctypes.Structure):
    """Two native signed CFIndex values, passed by value without packing."""

    _fields_ = [("location", CFIndex), ("length", CFIndex)]


class CFStringAPI(Protocol):
    """Trusted internal FFI; integer refs are never client-facing inputs."""

    def string_type_id(self) -> int:
        """Return the runtime CFString type ID."""
        ...

    def type_id(self, reference: int) -> int:
        """Inspect an owned or actively borrowed native object."""
        ...

    def create(self, units: tuple[int, ...]) -> int | None:
        """Copy explicit units and return one owned Create result."""
        ...

    def copy(self, reference: int) -> int | None:
        """Return one owned immutable snapshot, potentially aliasing the source."""
        ...

    def length(self, reference: int) -> int:
        """Return CFIndex count of UTF-16 units."""
        ...

    def characters(
        self,
        reference: int,
        length: int,
        buffer: ctypes.Array[ctypes.c_ushort],
    ) -> None:
        """Copy the entire range or fail; the native function returns void."""
        ...

    def release(self, reference: int) -> None:
        """Release one owned +1; the native function returns void."""
        ...


class _NativeAPI:
    def __init__(self) -> None:
        self._library = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        pointer = ctypes.c_void_p
        declarations = {
            "CFGetTypeID": ([pointer], CFTypeID),
            "CFStringGetTypeID": ([], CFTypeID),
            "CFStringGetLength": ([pointer], CFIndex),
            "CFStringGetCharacters": (
                [pointer, CFRange, ctypes.POINTER(UniChar)],
                None,
            ),
            "CFStringCreateCopy": ([pointer, pointer], pointer),
            "CFStringCreateWithCharacters": (
                [pointer, ctypes.POINTER(UniChar), CFIndex],
                pointer,
            ),
            "CFRelease": ([pointer], None),
        }
        for name, (arguments, result) in declarations.items():
            function = getattr(self._library, name)
            function.argtypes, function.restype = arguments, result

    def string_type_id(self) -> int:
        return cast("int", self._library.CFStringGetTypeID())

    def type_id(self, reference: int) -> int:
        return cast("int", self._library.CFGetTypeID(reference))

    def create(self, units: tuple[int, ...]) -> int | None:
        buffer = (UniChar * max(1, len(units)))(*units)
        result = self._library.CFStringCreateWithCharacters(None, buffer, len(units))
        return cast("int | None", result)

    def copy(self, reference: int) -> int | None:
        result = self._library.CFStringCreateCopy(None, reference)
        return cast("int | None", result)

    def length(self, reference: int) -> int:
        return cast("int", self._library.CFStringGetLength(reference))

    def characters(
        self,
        reference: int,
        length: int,
        buffer: ctypes.Array[ctypes.c_ushort],
    ) -> None:
        self._library.CFStringGetCharacters(reference, CFRange(0, length), buffer)

    def release(self, reference: int) -> None:
        self._library.CFRelease(reference)


def load_native_api() -> CFStringAPI:
    """Load only explicitly on the supported macOS LP64 ABI."""
    if sys.platform != "darwin" or (
        ctypes.sizeof(ctypes.c_void_p) != _WORD_BYTES
        or ctypes.sizeof(CFIndex) != _WORD_BYTES
        or ctypes.sizeof(CFTypeID) != _WORD_BYTES
        or ctypes.sizeof(UniChar) != _UNIT_BYTES
        or ctypes.sizeof(CFRange) != _RANGE_BYTES
        or CFRange.length.offset != _WORD_BYTES
    ):
        fail("unavailable")
    try:
        return _NativeAPI()
    except Exception:  # noqa: BLE001
        fail("unavailable")
