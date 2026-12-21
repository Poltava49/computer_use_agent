# Copyright 2026 Computer Use Agent contributors

"""Bounded CoreFoundation/Accessibility bridge for an owned test process."""

import ctypes
import sys
from typing import NoReturn, Protocol, cast

_MAX_CALLS = 32
_MAX_CHILDREN = 16


def _fail(reason: str = "unsupported") -> NoReturn:
    raise OSError(reason)


class API(Protocol):
    """Injectable foreign-function boundary; tests never load system frameworks."""

    def call(self, name: str, *args: object) -> int:
        """Call one declared function."""
        ...

    def boolean(self, *, value: bool) -> int:
        """Return a borrowed constant."""
        ...


class _Libraries:
    def __init__(self) -> None:
        self.cf = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        self.ax = ctypes.CDLL(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
        )
        pointer = ctypes.c_void_p
        declarations = {
            "CFRelease": ([pointer], None),
            "CFRetain": ([pointer], pointer),
            "CFEqual": ([pointer, pointer], ctypes.c_ubyte),
            "CFGetTypeID": ([pointer], ctypes.c_ulong),
            "CFArrayGetTypeID": ([], ctypes.c_ulong),
            "CFStringGetTypeID": ([], ctypes.c_ulong),
            "CFNumberGetTypeID": ([], ctypes.c_ulong),
            "CFBooleanGetTypeID": ([], ctypes.c_ulong),
            "CFBooleanGetValue": ([pointer], ctypes.c_ubyte),
            "CFNumberIsFloatType": ([pointer], ctypes.c_ubyte),
            "CFNumberGetValue": ([pointer, ctypes.c_long, pointer], ctypes.c_ubyte),
            "CFArrayGetCount": ([pointer], ctypes.c_long),
            "CFArrayGetValueAtIndex": ([pointer, ctypes.c_long], pointer),
            "CFStringCreateWithCString": (
                [pointer, ctypes.c_char_p, ctypes.c_uint32],
                pointer,
            ),
            "AXUIElementCreateApplication": ([ctypes.c_int], pointer),
            "AXUIElementGetTypeID": ([], ctypes.c_ulong),
            "AXIsProcessTrusted": ([], ctypes.c_ubyte),
            "AXUIElementSetMessagingTimeout": ([pointer, ctypes.c_float], ctypes.c_int),
            "AXUIElementCopyAttributeValue": (
                [pointer, pointer, pointer],
                ctypes.c_int,
            ),
            "AXUIElementIsAttributeSettable": (
                [pointer, pointer, pointer],
                ctypes.c_int,
            ),
            "AXUIElementSetAttributeValue": ([pointer, pointer, pointer], ctypes.c_int),
        }
        for name, (arguments, result) in declarations.items():
            function = getattr(self.ax if name.startswith("AX") else self.cf, name)
            function.argtypes, function.restype = arguments, result

    def call(self, name: str, *args: object) -> int:
        function = getattr(self.ax if name.startswith("AX") else self.cf, name)
        return int(function(*args) or 0)

    def boolean(self, *, value: bool) -> int:
        name = "kCFBooleanTrue" if value else "kCFBooleanFalse"
        return cast("int", ctypes.c_void_p.in_dll(self.cf, name).value)


class NativeBridge:
    """Retain exact AX objects; never rediscover a process after selection."""

    def __init__(self, pid: int, nonce: str, *, api: API | None = None) -> None:
        """Select one nonce-marked direct child in one owned application window."""
        if api is None and sys.platform != "darwin":
            _fail()
        self._api = api if api is not None else _Libraries()
        self._owned: list[int] = []
        self._calls = 0
        self._window = self._element = self._app = 0
        self._nonce = nonce
        try:
            if not self.trusted():
                _fail("denied")
            self._app = self._own(self._api.call("AXUIElementCreateApplication", pid))
            self._timeout(self._app)
            self._select()
        except BaseException:
            self.close()
            raise

    def _own(self, reference: int) -> int:
        if not reference:
            _fail()
        self._owned.append(reference)
        return reference

    def close(self) -> None:
        """Release after the caller has drained all workers under its lock."""
        for reference in reversed(self._owned):
            self._api.call("CFRelease", reference)
        self._owned.clear()
        self._app = self._window = self._element = 0

    def _ipc(self, name: str, *args: object) -> int:
        if self._calls >= _MAX_CALLS:
            _fail()
        self._calls += 1
        return self._api.call(name, *args)

    def _timeout(self, reference: int) -> None:
        if self._ipc("AXUIElementSetMessagingTimeout", reference, 0.25):
            _fail()

    def _string(self, text: str) -> int:
        reference = self._api.call(
            "CFStringCreateWithCString", None, text.encode(), 0x08000100
        )
        if not reference:
            _fail()
        return reference

    def _copy(self, element: int, attribute: str) -> int:
        key = self._string(attribute)
        result = ctypes.c_void_p()
        try:
            error = self._ipc(
                "AXUIElementCopyAttributeValue", element, key, ctypes.byref(result)
            )
            if error or not result.value:
                if result.value:
                    self._api.call("CFRelease", result.value)
                _fail()
            return result.value
        finally:
            self._api.call("CFRelease", key)

    def _equal_attribute(self, element: int, attribute: str, expected: int) -> bool:
        value = self._copy(element, attribute)
        try:
            return bool(self._api.call("CFEqual", value, expected))
        finally:
            self._api.call("CFRelease", value)

    def _text_equals(self, element: int, attribute: str, text: str) -> bool:
        expected = self._string(text)
        try:
            return self._equal_attribute(element, attribute, expected)
        finally:
            self._api.call("CFRelease", expected)

    def _array(self, element: int, attribute: str, maximum: int) -> list[int]:
        array = self._copy(element, attribute)
        try:
            if self._api.call("CFGetTypeID", array) != self._api.call(
                "CFArrayGetTypeID"
            ):
                _fail()
            count = self._api.call("CFArrayGetCount", array)
            if not 0 < count <= maximum:
                _fail()
            references = []
            for index in range(count):
                ref = self._api.call("CFArrayGetValueAtIndex", array, index)
                if not ref or self._api.call("CFGetTypeID", ref) != self._api.call(
                    "AXUIElementGetTypeID"
                ):
                    _fail()
                references.append(self._own(self._api.call("CFRetain", ref)))
            return references
        finally:
            self._api.call("CFRelease", array)

    def _select(self) -> None:
        self._window = self._array(self._app, "AXWindows", 1)[0]
        self._timeout(self._window)
        if not self._text_equals(self._window, "AXIdentifier", self._nonce + ":window"):
            _fail()
        selected = []
        for child in self._array(self._window, "AXChildren", _MAX_CHILDREN):
            self._timeout(child)
            if self._text_equals(child, "AXIdentifier", self._nonce + ":checkbox"):
                selected.append(child)
        if len(selected) != 1:
            _fail()
        self._element = selected[0]
        if not self._matches():
            _fail()

    def trusted(self) -> bool:
        """Check permission without prompting or enumerating applications."""
        return bool(self._api.call("AXIsProcessTrusted"))

    def matches(self) -> bool:
        """Begin one bounded operation and revalidate the retained target."""
        self._calls = 0
        return self._matches()

    def _matches(self) -> bool:
        if not self._element:
            return False
        windows = self._copy(self._app, "AXWindows")
        try:
            if self._api.call("CFGetTypeID", windows) != self._api.call(
                "CFArrayGetTypeID"
            ):
                return False
            if self._api.call("CFArrayGetCount", windows) != 1:
                return False
            current = self._api.call("CFArrayGetValueAtIndex", windows, 0)
            if not current or self._api.call("CFGetTypeID", current) != self._api.call(
                "AXUIElementGetTypeID"
            ):
                return False
            if not self._api.call("CFEqual", current, self._window):
                return False
        finally:
            self._api.call("CFRelease", windows)
        return (
            self._text_equals(self._window, "AXIdentifier", self._nonce + ":window")
            and self._member()
            and self._equal_attribute(self._element, "AXParent", self._window)
            and self._equal_attribute(self._element, "AXWindow", self._window)
            and self._text_equals(
                self._element, "AXIdentifier", self._nonce + ":checkbox"
            )
            and self._text_equals(self._element, "AXRole", "AXCheckBox")
            and self._enabled()
        )

    def _member(self) -> bool:
        children = self._copy(self._window, "AXChildren")
        try:
            if self._api.call("CFGetTypeID", children) != self._api.call(
                "CFArrayGetTypeID"
            ):
                return False
            count = self._api.call("CFArrayGetCount", children)
            if not 0 < count <= _MAX_CHILDREN:
                return False
            found = 0
            for index in range(count):
                child = self._api.call("CFArrayGetValueAtIndex", children, index)
                if not child or self._api.call("CFGetTypeID", child) != self._api.call(
                    "AXUIElementGetTypeID"
                ):
                    return False
                found += int(bool(self._api.call("CFEqual", child, self._element)))
            return found == 1
        finally:
            self._api.call("CFRelease", children)

    def _enabled(self) -> bool:
        value = self._copy(self._element, "AXEnabled")
        try:
            return self._api.call("CFGetTypeID", value) == self._api.call(
                "CFBooleanGetTypeID"
            ) and bool(self._api.call("CFBooleanGetValue", value))
        finally:
            self._api.call("CFRelease", value)

    def read_value(self) -> bool | None:
        """Decode only native booleans and exact integer zero/one."""
        value = self._copy(self._element, "AXValue")
        try:
            kind = self._api.call("CFGetTypeID", value)
            if kind == self._api.call("CFBooleanGetTypeID"):
                return bool(self._api.call("CFBooleanGetValue", value))
            if kind != self._api.call("CFNumberGetTypeID") or self._api.call(
                "CFNumberIsFloatType", value
            ):
                return None
            number = ctypes.c_int64()
            if not self._api.call(
                "CFNumberGetValue", value, 4, ctypes.byref(number)
            ) or number.value not in (0, 1):
                return None
            return bool(number.value)
        finally:
            self._api.call("CFRelease", value)

    def settable(self) -> bool:
        """Require direct AXValue mutation support."""
        key = self._string("AXValue")
        result = ctypes.c_ubyte()
        try:
            if self._ipc(
                "AXUIElementIsAttributeSettable",
                self._element,
                key,
                ctypes.byref(result),
            ):
                _fail()
            return bool(result.value)
        finally:
            self._api.call("CFRelease", key)

    def set_value(self, *, desired: bool) -> None:
        """Invoke the native setter once; errors never promise no effect."""
        if type(desired) is not bool:
            _fail()
        key = self._string("AXValue")
        try:
            if self._ipc(
                "AXUIElementSetAttributeValue",
                self._element,
                key,
                self._api.boolean(value=desired),
            ):
                _fail("unknown")
        finally:
            self._api.call("CFRelease", key)
