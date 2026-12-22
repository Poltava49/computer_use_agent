# Copyright 2026 Computer Use Agent contributors
"""Public CoreGraphics process discovery; names remain local untrusted labels."""

import ctypes
import os
import sys
from typing import Protocol

from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_native import API as _WINDOW_API
from computer_use_agent.window_native import _Libraries as _WindowLibraries
from computer_use_agent.window_picker_contracts import Application

_MAX_RECORDS = 256
_MAX_APPLICATIONS = 32
_MAX_LABEL = 64
_PID_MAX = 2_147_483_647


def _fail(reason: str = "unsupported") -> None:
    raise WindowReadError(reason)


class API(_WINDOW_API, Protocol):
    """Public native capabilities for local catalogs and retained window readers."""

    def applications(self) -> tuple[Application, ...]:
        """Return bounded unique onscreen application candidates."""
        ...

    def text(self, ref: int) -> str:
        """Decode at most 64 UTF-16 code units from a borrowed CFString."""
        ...


class _Range(ctypes.Structure):
    _fields_ = [("location", ctypes.c_long), ("length", ctypes.c_long)]


class _Libraries(_WindowLibraries):
    """Extend declared public CF/AX ABI with metadata-only CoreGraphics access."""

    def __init__(self) -> None:
        if sys.platform != "darwin":
            _fail()
        super().__init__()
        self.cg = ctypes.CDLL(
            "/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics"
        )
        pointer = ctypes.c_void_p
        declarations = {
            "CFDictionaryGetTypeID": ([], ctypes.c_ulong),
            "CFDictionaryGetValue": ([pointer, pointer], pointer),
            "CFNumberGetTypeID": ([], ctypes.c_ulong),
            "CFNumberIsFloatType": ([pointer], ctypes.c_ubyte),
            "CFNumberGetValue": ([pointer, ctypes.c_long, pointer], ctypes.c_ubyte),
            "CFStringGetLength": ([pointer], ctypes.c_long),
            "CFStringGetCharacters": ([pointer, _Range, pointer], None),
        }
        for name, (arguments, result) in declarations.items():
            function = getattr(self.cf, name)
            function.argtypes, function.restype = arguments, result
        self.cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        self.cg.CGWindowListCopyWindowInfo.restype = pointer
        self._keys = {
            name: int(ctypes.c_void_p.in_dll(self.cg, symbol).value or 0)
            for name, symbol in (
                ("pid", "kCGWindowOwnerPID"),
                ("name", "kCGWindowOwnerName"),
                ("layer", "kCGWindowLayer"),
            )
        }
        if not all(self._keys.values()):
            _fail()

    def call(self, name: str, *args: object) -> int:
        if name == "CGWindowListCopyWindowInfo":
            return int(self.cg.CGWindowListCopyWindowInfo(*args) or 0)
        return super().call(name, *args)

    def text(self, ref: int) -> str:
        """Decode a bounded borrowed CFString without allocating from its length."""
        if not ref or self.call("CFGetTypeID", ref) != self.call("CFStringGetTypeID"):
            _fail()
        length = self.call("CFStringGetLength", ref)
        if length < 0:
            _fail()
        count = min(length, _MAX_LABEL)
        buffer = (ctypes.c_uint16 * count)()
        self.call("CFStringGetCharacters", ref, _Range(0, count), buffer)
        encoding = "utf-16-le" if sys.byteorder == "little" else "utf-16-be"
        return bytes(buffer).decode(encoding, errors="replace")

    def _integer(self, ref: int) -> int:
        if (
            not ref
            or self.call("CFGetTypeID", ref) != self.call("CFNumberGetTypeID")
            or self.call("CFNumberIsFloatType", ref)
        ):
            _fail()
        value = ctypes.c_int32()
        # Public CFNumberType kCFNumberSInt32Type=3; false means conversion loss.
        if not self.call("CFNumberGetValue", ref, 3, ctypes.byref(value)):
            _fail()
        return value.value

    def _entry(self, ref: int) -> Application | None:
        if not ref or self.call("CFGetTypeID", ref) != self.call(
            "CFDictionaryGetTypeID"
        ):
            _fail()
        layer = self._integer(
            self.call("CFDictionaryGetValue", ref, self._keys["layer"])
        )
        pid = self._integer(self.call("CFDictionaryGetValue", ref, self._keys["pid"]))
        if not 0 < pid <= _PID_MAX:
            _fail()
        if layer != 0 or pid == os.getpid():
            return None
        name = self.call("CFDictionaryGetValue", ref, self._keys["name"])
        label = self.text(name) if name else "Application"
        return Application(pid, label or "Application")

    def applications(self) -> tuple[Application, ...]:
        """Read only owner PID/name/layer; release the copied array on every path."""
        array = self.call("CGWindowListCopyWindowInfo", 0x11, 0)
        if not array:
            _fail()
        try:
            if self.call("CFGetTypeID", array) != self.call("CFArrayGetTypeID"):
                _fail()
            count = self.call("CFArrayGetCount", array)
            if not 0 <= count <= _MAX_RECORDS:
                _fail("budget")
            result: dict[int, Application] = {}
            for index in range(count):
                entry = self._entry(self.call("CFArrayGetValueAtIndex", array, index))
                if entry is not None:
                    result.setdefault(entry.pid, entry)
                if len(result) > _MAX_APPLICATIONS:
                    _fail("budget")
            return tuple(result.values())
        finally:
            self.call("CFRelease", array)
