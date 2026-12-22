# Copyright 2026 Computer Use Agent contributors

"""Bounded read-only AX access to one explicitly selected process/window."""

import ctypes
import sys
from typing import NoReturn, Protocol

from computer_use_agent.window_contracts import NativeNode, NativeTree, WindowReadError

_MAX_CALLS = 384
_MAX_NODES = 64
_MAX_CHILDREN = 16
_MAX_DEPTH = 4
_MAX_WINDOWS = 64
_PID_MAX = 2_147_483_647
_ZOMBIE = 5
_INCARNATION_PARTS = 2
_USEC_PER_SECOND = 1_000_000
_ABSENT = {-25205, -25212}
_ROLES = {
    "AXWindow": "window",
    "AXGroup": "group",
    "AXButton": "button",
    "AXTextField": "text_field",
    "AXTextArea": "text_field",
    "AXSecureTextField": "text_field",
    "AXCheckBox": "checkbox",
}


def _fail(reason: str) -> NoReturn:
    raise WindowReadError(reason)


class _ProcBSDInfo(ctypes.Structure):
    """Public sys/proc_info.h ABI: PROC_PIDTBSDINFO, not a private flavor."""

    _fields_ = [
        ("pbi_flags", ctypes.c_uint32),
        ("pbi_status", ctypes.c_uint32),
        ("pbi_xstatus", ctypes.c_uint32),
        ("pbi_pid", ctypes.c_uint32),
        ("pbi_ppid", ctypes.c_uint32),
        ("pbi_uid", ctypes.c_uint32),
        ("pbi_gid", ctypes.c_uint32),
        ("pbi_ruid", ctypes.c_uint32),
        ("pbi_rgid", ctypes.c_uint32),
        ("pbi_svuid", ctypes.c_uint32),
        ("pbi_svgid", ctypes.c_uint32),
        ("rfu_1", ctypes.c_uint32),
        ("pbi_comm", ctypes.c_char * 16),
        ("pbi_name", ctypes.c_char * 32),
        ("pbi_nfiles", ctypes.c_uint32),
        ("pbi_pgid", ctypes.c_uint32),
        ("pbi_pjobc", ctypes.c_uint32),
        ("e_tdev", ctypes.c_uint32),
        ("e_tpgid", ctypes.c_uint32),
        ("pbi_nice", ctypes.c_int32),
        ("pbi_start_tvsec", ctypes.c_uint64),
        ("pbi_start_tvusec", ctypes.c_uint64),
    ]


class API(Protocol):
    """Injectable FFI boundary, without any UI writing capability."""

    def call(self, name: str, *args: object) -> int:
        """Invoke a declared CF/AX operation."""
        ...

    def incarnation(self, pid: int) -> tuple[int, int]:
        """Read the process start timestamp without exposing process metadata."""
        ...


class _Libraries:
    def __init__(self) -> None:
        self.cf = ctypes.CDLL(
            "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
        )
        self.ax = ctypes.CDLL(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
        )
        self.proc = ctypes.CDLL("/usr/lib/libproc.dylib")
        pointer = ctypes.c_void_p
        declarations = {
            "CFRelease": ([pointer], None),
            "CFRetain": ([pointer], pointer),
            "CFEqual": ([pointer, pointer], ctypes.c_ubyte),
            "CFGetTypeID": ([pointer], ctypes.c_ulong),
            "CFArrayGetTypeID": ([], ctypes.c_ulong),
            "CFStringGetTypeID": ([], ctypes.c_ulong),
            "CFBooleanGetTypeID": ([], ctypes.c_ulong),
            "CFBooleanGetValue": ([pointer], ctypes.c_ubyte),
            "CFArrayGetCount": ([pointer], ctypes.c_long),
            "CFArrayGetValueAtIndex": ([pointer, ctypes.c_long], pointer),
            "CFStringCreateWithCString": (
                [pointer, ctypes.c_char_p, ctypes.c_uint32],
                pointer,
            ),
            "AXUIElementCreateApplication": ([ctypes.c_int], pointer),
            "AXUIElementGetTypeID": ([], ctypes.c_ulong),
            "AXIsProcessTrusted": ([], ctypes.c_ubyte),
            "AXUIElementGetPid": ([pointer, pointer], ctypes.c_int),
            "AXUIElementSetMessagingTimeout": ([pointer, ctypes.c_float], ctypes.c_int),
            "AXUIElementCopyAttributeValue": (
                [pointer, pointer, pointer],
                ctypes.c_int,
            ),
            "AXUIElementGetAttributeValueCount": (
                [pointer, pointer, pointer],
                ctypes.c_int,
            ),
            "AXUIElementCopyAttributeValues": (
                [pointer, pointer, ctypes.c_long, ctypes.c_long, pointer],
                ctypes.c_int,
            ),
        }
        for name, (arguments, result) in declarations.items():
            function = getattr(self.ax if name.startswith("AX") else self.cf, name)
            function.argtypes, function.restype = arguments, result
        self.proc.proc_pidinfo.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            pointer,
            ctypes.c_int,
        ]
        self.proc.proc_pidinfo.restype = ctypes.c_int

    def call(self, name: str, *args: object) -> int:
        function = getattr(self.ax if name.startswith("AX") else self.cf, name)
        return int(function(*args) or 0)

    def incarnation(self, pid: int) -> tuple[int, int]:
        info = _ProcBSDInfo()
        size = ctypes.sizeof(info)
        # Public Darwin SDK PROC_PIDTBSDINFO=3; the kernel returns exact bytes.
        result = self.proc.proc_pidinfo(pid, 3, 0, ctypes.byref(info), size)
        if (
            result != size
            or info.pbi_pid != pid
            or info.pbi_status == _ZOMBIE
            or info.pbi_flags & 4
            or info.pbi_start_tvsec == 0
            or info.pbi_start_tvusec >= _USEC_PER_SECOND
        ):
            _fail("target_changed")
        return info.pbi_start_tvsec, info.pbi_start_tvusec


class NativeWindowReader:
    """Retain one window, never reselect and never write to the application."""

    def __init__(
        self, pid: int, window_index: int, *, consent: bool, api: API | None = None
    ) -> None:
        """Validate local consent before loading native libraries."""
        if (
            type(pid) is not int
            or not 0 < pid <= _PID_MAX
            or type(window_index) is not int
            or not 0 <= window_index < _MAX_WINDOWS
            or consent is not True
            or (api is None and sys.platform != "darwin")
        ):
            _fail("unsupported")
        self._api = api if api is not None else _Libraries()
        self._pid = pid
        self._app = self._window = 0
        self._temps: list[int] = []
        self._calls = 0
        self._revoked: str | None = None
        try:
            self._trusted()
            self._incarnation = self._api.incarnation(pid)
            self._app = self._api.call("AXUIElementCreateApplication", pid)
            if not self._app:
                _fail("unsupported")
            self._timeout(self._app)
            windows, _ = self._array(self._app, "AXWindows", _MAX_WINDOWS)
            if window_index >= len(windows):
                _fail("target_changed")
            self._window = windows[window_index]
            self._temps.remove(self._window)
            self._timeout(self._window)
            self._validate()
        except BaseException:
            self.close()
            raise
        finally:
            self._clear_temps()

    @classmethod
    def _adopt_retained(
        cls,
        *,
        pid: int,
        incarnation: tuple[int, int],
        app: int,
        window: int,
        api: API,
    ) -> "NativeWindowReader":
        """Retain exact trusted handles without repeating an index selection."""
        if (
            type(pid) is not int
            or not 0 < pid <= _PID_MAX
            or type(incarnation) is not tuple
            or len(incarnation) != _INCARNATION_PARTS
            or any(type(value) is not int or value < 0 for value in incarnation)
            or type(app) is not int
            or app <= 0
            or type(window) is not int
            or window <= 0
        ):
            _fail("unsupported")
        self = cls.__new__(cls)
        self._api, self._pid, self._incarnation = api, pid, incarnation
        self._app = self._window = self._calls = 0
        self._temps = []
        self._revoked = None
        try:
            self._trusted()
            if api.incarnation(pid) != incarnation:
                _fail("target_changed")
            self._app = api.call("CFRetain", app)
            if not self._app:
                _fail("unsupported")
            self._window = api.call("CFRetain", window)
            if not self._window:
                _fail("unsupported")
            self._timeout(self._app)
            self._timeout(self._window)
            self._validate()
            self._clear_temps()
        except BaseException:
            self.close()
            raise
        return self

    def _ipc(self, name: str, *args: object) -> int:
        if self._calls >= _MAX_CALLS:
            _fail("budget")
        self._calls += 1
        return self._api.call(name, *args)

    @staticmethod
    def _check(error: int) -> None:
        if error:
            reason = {-25202: "target_changed", -25204: "timeout", -25211: "denied"}
            _fail(reason.get(error, "unsupported"))

    def _trusted(self) -> None:
        if not self._api.call("AXIsProcessTrusted"):
            _fail("denied")

    def _timeout(self, element: int) -> None:
        self._check(self._ipc("AXUIElementSetMessagingTimeout", element, 0.1))

    def _string(self, text: str) -> int:
        reference = self._api.call(
            "CFStringCreateWithCString", None, text.encode(), 0x08000100
        )
        if not reference:
            _fail("unsupported")
        return reference

    def _copy(self, element: int, attribute: str, *, optional: bool = False) -> int:
        key = self._string(attribute)
        value = ctypes.c_void_p()
        try:
            error = self._ipc(
                "AXUIElementCopyAttributeValue", element, key, ctypes.byref(value)
            )
            if error or not value.value:
                if value.value:
                    self._api.call("CFRelease", value.value)
                if optional and error in _ABSENT:
                    return 0
                self._check(error)
                _fail("unsupported")
            self._temps.append(value.value)
            return value.value
        finally:
            self._api.call("CFRelease", key)

    def _release(self, reference: int) -> None:
        self._temps.remove(reference)
        self._api.call("CFRelease", reference)

    def _clear_temps(self) -> None:
        references = list(reversed(self._temps))
        self._temps.clear()
        self._free(references)

    def _free(self, references: list[int]) -> None:
        """Attempt every release exactly once and report any failure safely."""
        failed = False
        for reference in references:
            try:
                self._api.call("CFRelease", reference)
            except Exception:  # noqa: BLE001 -- drain independent owned references.
                failed = True
        if failed:
            _fail("unsupported")

    def _array(
        self, element: int, attribute: str, maximum: int
    ) -> tuple[list[int], bool]:
        key = self._string(attribute)
        count = ctypes.c_long()
        array = ctypes.c_void_p()
        try:
            error = self._ipc(
                "AXUIElementGetAttributeValueCount", element, key, ctypes.byref(count)
            )
            if attribute == "AXChildren" and error in _ABSENT:
                return [], False
            self._check(error)
            if count.value < 0:
                _fail("unsupported")
            if attribute == "AXWindows" and count.value > maximum:
                _fail("budget")
            limited = min(count.value, maximum)
            if not limited:
                return [], bool(count.value)
            error = self._ipc(
                "AXUIElementCopyAttributeValues",
                element,
                key,
                0,
                limited,
                ctypes.byref(array),
            )
            self._check(error)
            if not array.value:
                _fail("unsupported")
            return self._retain_array(array.value, limited), count.value > maximum
        finally:
            self._free([array.value, key] if array.value else [key])

    def _retain_array(self, array: int, maximum: int) -> list[int]:
        if self._api.call("CFGetTypeID", array) != self._api.call("CFArrayGetTypeID"):
            _fail("unsupported")
        count = self._api.call("CFArrayGetCount", array)
        # A count/copy race is not a configured traversal limit: reject it.
        if count != maximum:
            _fail("unsupported")
        children = []
        for index in range(count):
            ref = self._api.call("CFArrayGetValueAtIndex", array, index)
            if not ref or self._api.call("CFGetTypeID", ref) != self._api.call(
                "AXUIElementGetTypeID"
            ):
                _fail("unsupported")
            retained = self._api.call("CFRetain", ref)
            if not retained:
                _fail("unsupported")
            self._temps.append(retained)
            children.append(retained)
        return children

    def _role(self, element: int) -> str:
        value = self._copy(element, "AXRole")
        try:
            if self._api.call("CFGetTypeID", value) != self._api.call(
                "CFStringGetTypeID"
            ):
                _fail("unsupported")
            for native_role, role in _ROLES.items():
                expected = self._string(native_role)
                try:
                    if self._api.call("CFEqual", value, expected):
                        return role
                finally:
                    self._api.call("CFRelease", expected)
            return "other"
        finally:
            self._release(value)

    def _enabled(self, element: int) -> bool | None:
        value = self._copy(element, "AXEnabled", optional=True)
        if not value:
            return None
        try:
            if self._api.call("CFGetTypeID", value) != self._api.call(
                "CFBooleanGetTypeID"
            ):
                return None
            return bool(self._api.call("CFBooleanGetValue", value))
        finally:
            self._release(value)

    def _check_pid(self, element: int) -> None:
        pid = ctypes.c_int()
        self._check(self._ipc("AXUIElementGetPid", element, ctypes.byref(pid)))
        if pid.value != self._pid:
            _fail("target_changed")

    def _validate(self) -> None:
        self._trusted()
        if self._api.incarnation(self._pid) != self._incarnation:
            _fail("target_changed")
        self._check_pid(self._app)
        self._check_pid(self._window)
        windows, _ = self._array(self._app, "AXWindows", _MAX_WINDOWS)
        if (
            sum(bool(self._api.call("CFEqual", ref, self._window)) for ref in windows)
            != 1
            or self._role(self._window) != "window"
        ):
            _fail("target_changed")
        for ref in windows:
            self._release(ref)

    def read(self) -> NativeTree:
        """Read fresh structure; discard every partial result on native failure."""
        if self._revoked is not None:
            raise WindowReadError(self._revoked)
        self._calls = 0
        try:
            self._validate()
            nodes: list[NativeNode] = []
            seen: list[int] = []
            truncated = self._walk(self._window, None, 0, 0, nodes=nodes, seen=seen)
            self._validate()
            return NativeTree(nodes=tuple(nodes), truncated=truncated)
        except WindowReadError as error:
            if error.reason in {"denied", "target_changed"}:
                self._revoked = error.reason
            raise
        finally:
            self._clear_temps()

    def _walk(
        self,
        ref: int,
        parent: int | None,
        index: int,
        depth: int,
        *,
        nodes: list[NativeNode],
        seen: list[int],
    ) -> bool:
        if any(self._api.call("CFEqual", ref, previous) for previous in seen):
            return True
        if len(nodes) >= _MAX_NODES:
            return True
        self._timeout(ref)
        self._check_pid(ref)
        if parent is not None:
            window = self._copy(ref, "AXWindow")
            try:
                if not self._api.call("CFEqual", window, self._window):
                    _fail("target_changed")
            finally:
                self._release(window)
        role = "window" if parent is None else self._role(ref)
        number = len(nodes)
        nodes.append(
            NativeNode(
                role=role, parent=parent, index=index, enabled=self._enabled(ref)
            )
        )
        seen.append(ref)
        if role == "text_field":
            return False
        children, truncated = self._array(
            ref, "AXChildren", _MAX_CHILDREN if depth < _MAX_DEPTH else 0
        )
        for child_index, child in enumerate(children):
            child_truncated = self._walk(
                child, number, child_index, depth + 1, nodes=nodes, seen=seen
            )
            truncated = truncated or child_truncated
        return truncated

    def close(self) -> None:
        """Revoke access and release handles; never terminate the target."""
        self._revoked = "closed"
        references = list(reversed(self._temps))
        references.extend(ref for ref in (self._window, self._app) if ref)
        self._temps.clear()
        self._window = self._app = 0
        self._free(references)
