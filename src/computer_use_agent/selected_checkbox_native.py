# Copyright 2026 Computer Use Agent contributors
"""One retained checkbox chain, with explicit direct AXValue mutation only."""

import ctypes
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import NoReturn, Protocol, cast

from computer_use_agent.execution import TargetChangedError
from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_native import _Libraries as _ReadLibraries

_MAX_CALLS = 384
_MAX_WINDOWS = 64
_MAX_CHILDREN = 16
_MAX_DEPTH = 4
_PID_MAX = 2_147_483_647
_INVALID_ELEMENT = -25202
_INCARNATION_FIELDS = 2
_MICROSECONDS_PER_SECOND = 1_000_000
_MIN_CHAIN = 2


def _fail(reason: str = "unsupported") -> NoReturn:
    raise OSError(reason) from None


def _validate_local(
    pid: int,
    window_index: int,
    path: tuple[int, ...],
    *,
    consent: bool,
    native: bool,
) -> None:
    if (
        type(pid) is not int
        or not 0 < pid <= _PID_MAX
        or type(window_index) is not int
        or not 0 <= window_index < _MAX_WINDOWS
        or type(path) is not tuple
        or not 0 < len(path) <= _MAX_DEPTH
        or any(
            type(index) is not int or not 0 <= index < _MAX_CHILDREN for index in path
        )
        or consent is not True
        or (native and sys.platform != "darwin")
    ):
        _fail()


def _validate_adoption(
    pid: int, incarnation: tuple[int, int], app: int, chain: tuple[int, ...]
) -> None:
    if (
        type(pid) is not int
        or not 0 < pid <= _PID_MAX
        or type(incarnation) is not tuple
        or len(incarnation) != _INCARNATION_FIELDS
        or any(type(value) is not int for value in incarnation)
        or incarnation[0] <= 0
        or not 0 <= incarnation[1] < _MICROSECONDS_PER_SECOND
        or type(app) is not int
        or app <= 0
        or type(chain) is not tuple
        or not _MIN_CHAIN <= len(chain) <= _MAX_DEPTH + 1
        or any(type(ref) is not int or ref <= 0 for ref in chain)
        or len(set(chain)) != len(chain)
        or app in chain
    ):
        _fail()


def _adoption_error(error: BaseException) -> NoReturn:
    if isinstance(error, TargetChangedError):
        reason = "target_changed"
        raise TargetChangedError(reason) from None
    if isinstance(error, WindowReadError) and error.reason in {
        "denied",
        "target_changed",
        "unsupported",
        "budget",
        "timeout",
        "closed",
    }:
        raise WindowReadError(error.reason) from None
    if isinstance(error, OSError) and str(error) in {
        "denied",
        "unsupported",
        "budget",
        "target_changed",
    }:
        _fail(str(error))
    if not isinstance(error, Exception):
        raise error
    _fail()


class API(Protocol):
    """Narrow FFI interface; only this adapter declares write functions."""

    def call(self, name: str, *args: object) -> int:
        """Invoke a declared operation."""
        ...

    def incarnation(self, pid: int) -> tuple[int, int]:
        """Read the public libproc process start timestamp."""
        ...

    def boolean(self, *, value: bool) -> int:
        """Return a borrowed CFBoolean constant."""
        ...


class _Libraries(_ReadLibraries):
    def __init__(self) -> None:
        super().__init__()
        pointer = ctypes.c_void_p
        declarations = {
            "CFNumberGetTypeID": ([], ctypes.c_ulong),
            "CFNumberIsFloatType": ([pointer], ctypes.c_ubyte),
            "CFNumberGetValue": ([pointer, ctypes.c_long, pointer], ctypes.c_ubyte),
            "AXUIElementIsAttributeSettable": (
                [pointer, pointer, pointer],
                ctypes.c_int,
            ),
            "AXUIElementSetAttributeValue": ([pointer, pointer, pointer], ctypes.c_int),
        }
        for name, (arguments, result) in declarations.items():
            function = getattr(self.ax if name.startswith("AX") else self.cf, name)
            function.argtypes, function.restype = arguments, result

    def boolean(self, *, value: bool) -> int:
        name = "kCFBooleanTrue" if value else "kCFBooleanFalse"
        return cast("int", ctypes.c_void_p.in_dll(self.cf, name).value)


class SelectedCheckboxNative:
    """Bind once; retain every exact object and never rediscover the target."""

    def __init__(
        self,
        pid: int,
        window_index: int,
        path: tuple[int, ...],
        *,
        consent: bool,
        api: API | None = None,
    ) -> None:
        """Reject untrusted selectors before native I/O."""
        _validate_local(pid, window_index, path, consent=consent, native=api is None)
        self._api = api if api is not None else _Libraries()
        self._pid = pid
        self._app = 0
        self._chain: list[int] = []
        self._calls = 0
        self._changed = self._closed = self._denied = False
        try:
            if not self.trusted():
                _fail("denied")
            self._incarnation = self._process()
            self._app = self._api.call("AXUIElementCreateApplication", pid)
            if not self._app:
                _fail()
            self._timeout(self._app)
            self._pid_matches(self._app)
            with self._array(self._app, "AXWindows", _MAX_WINDOWS) as windows:
                if window_index >= len(windows):
                    self._target_changed()
                self._retain(windows[window_index])
            window = self._chain[0]
            self._timeout(window)
            self._pid_matches(window)
            if not self._role(window, "AXWindow"):
                self._target_changed()
            for index in path:
                parent = self._chain[-1]
                self._timeout(parent)
                with self._array(parent, "AXChildren", _MAX_CHILDREN) as children:
                    if index >= len(children):
                        self._target_changed()
                    self._retain(children[index])
                child = self._chain[-1]
                self._timeout(child)
                self._pid_matches(child)
                if not self._attribute_equals(
                    child, "AXParent", parent
                ) or not self._attribute_equals(child, "AXWindow", window):
                    self._target_changed()
            self._timeout(self._chain[-1])
            if not self.matches():
                _fail()
        except BaseException:
            self.close()
            raise

    @classmethod
    def _adopt_retained(
        cls,
        *,
        pid: int,
        incarnation: tuple[int, int],
        app: int,
        chain: tuple[int, ...],
        api: API,
    ) -> "SelectedCheckboxNative":
        """Own and revalidate a trusted local chain without repeating selectors."""
        _validate_adoption(pid, incarnation, app, chain)
        self = _AdoptedCheckboxNative.__new__(_AdoptedCheckboxNative)
        self._adopting = True
        self._api = api
        self._pid = pid
        self._incarnation = incarnation
        self._app = 0
        self._chain = []
        self._calls = 0
        self._changed = self._closed = self._denied = False
        try:
            if not self.trusted():
                _fail("denied")
            if self._process() != incarnation:
                self._target_changed()
            self._app = api.call("CFRetain", app)
            if not self._app:
                _fail()
            self._timeout(self._app)
            for ref in chain:
                self._retain(ref)
                self._timeout(self._chain[-1])
            if not self.matches():
                _fail()
            # Detect identity loss during role/enabled reads before publishing.
            self._validate()
        except BaseException as error:  # noqa: BLE001 -- release ownership even on cancellation.
            # Cleanup must not replace the safe admission failure.
            with suppress(Exception):
                self.close()
            _adoption_error(error)
        self._adopting = False
        return self

    def _target_changed(self) -> NoReturn:
        self._changed = True
        reason = "target_changed"
        raise TargetChangedError(reason) from None

    def _process(self) -> tuple[int, int]:
        try:
            return self._api.incarnation(self._pid)
        except WindowReadError:
            self._target_changed()

    def _retain(self, ref: int) -> None:
        if any(self._api.call("CFEqual", ref, previous) for previous in self._chain):
            self._target_changed()
        owned = self._api.call("CFRetain", ref)
        if not owned:
            _fail()
        self._chain.append(owned)

    def _ipc(self, name: str, *args: object) -> int:
        if self._calls >= _MAX_CALLS:
            _fail("budget")
        self._calls += 1
        return self._api.call(name, *args)

    def _check(self, error: int) -> None:
        if error == _INVALID_ELEMENT:
            self._target_changed()
        if error:
            _fail()

    def _timeout(self, ref: int) -> None:
        self._check(self._ipc("AXUIElementSetMessagingTimeout", ref, 0.1))

    @contextmanager
    def _string(self, text: str) -> Iterator[int]:
        ref = self._api.call(
            "CFStringCreateWithCString", None, text.encode(), 0x08000100
        )
        if not ref:
            _fail()
        try:
            yield ref
        finally:
            self._api.call("CFRelease", ref)

    @contextmanager
    def _copy(self, element: int, attribute: str) -> Iterator[int]:
        result = ctypes.c_void_p()
        with self._string(attribute) as key:
            try:
                self._check(
                    self._ipc(
                        "AXUIElementCopyAttributeValue",
                        element,
                        key,
                        ctypes.byref(result),
                    )
                )
                if not result.value:
                    _fail()
                yield result.value
            finally:
                if result.value:
                    self._api.call("CFRelease", result.value)

    @contextmanager
    def _array(self, element: int, attribute: str, maximum: int) -> Iterator[list[int]]:
        count = ctypes.c_long()
        result = ctypes.c_void_p()
        with self._string(attribute) as key:
            try:
                self._check(
                    self._ipc(
                        "AXUIElementGetAttributeValueCount",
                        element,
                        key,
                        ctypes.byref(count),
                    )
                )
                if not 0 <= count.value <= maximum:
                    _fail("budget")
                if count.value == 0:
                    yield []
                    return
                self._check(
                    self._ipc(
                        "AXUIElementCopyAttributeValues",
                        element,
                        key,
                        0,
                        count.value,
                        ctypes.byref(result),
                    )
                )
                if not result.value or self._api.call(
                    "CFGetTypeID", result.value
                ) != self._api.call("CFArrayGetTypeID"):
                    _fail()
                if self._api.call("CFArrayGetCount", result.value) != count.value:
                    _fail()
                refs = [
                    self._api.call("CFArrayGetValueAtIndex", result.value, index)
                    for index in range(count.value)
                ]
                if any(
                    not ref
                    or self._api.call("CFGetTypeID", ref)
                    != self._api.call("AXUIElementGetTypeID")
                    for ref in refs
                ):
                    _fail()
                yield refs
            finally:
                if result.value:
                    self._api.call("CFRelease", result.value)

    def _attribute_equals(self, element: int, attribute: str, expected: int) -> bool:
        with self._copy(element, attribute) as value:
            return bool(self._api.call("CFEqual", value, expected))

    def _role(self, element: int, expected: str) -> bool:
        with self._string(expected) as value:
            return self._attribute_equals(element, "AXRole", value)

    def _pid_matches(self, element: int) -> None:
        pid = ctypes.c_int()
        self._check(self._ipc("AXUIElementGetPid", element, ctypes.byref(pid)))
        if pid.value != self._pid:
            self._target_changed()

    def _validate(self) -> None:
        if self._changed:
            self._target_changed()
        if not self.trusted():
            _fail("denied")
        if self._process() != self._incarnation:
            self._target_changed()
        self._pid_matches(self._app)
        window = self._chain[0]
        with self._array(self._app, "AXWindows", _MAX_WINDOWS) as windows:
            if (
                sum(bool(self._api.call("CFEqual", ref, window)) for ref in windows)
                != 1
            ):
                self._target_changed()
        if not self._role(window, "AXWindow"):
            self._target_changed()
        for position, ref in enumerate(self._chain):
            self._pid_matches(ref)
            if position == 0:
                continue
            parent = self._chain[position - 1]
            with self._array(parent, "AXChildren", _MAX_CHILDREN) as children:
                if (
                    sum(
                        bool(self._api.call("CFEqual", child, ref))
                        for child in children
                    )
                    != 1
                ):
                    self._target_changed()
            if not self._attribute_equals(
                ref, "AXParent", parent
            ) or not self._attribute_equals(ref, "AXWindow", window):
                self._target_changed()

    def _enabled(self) -> bool:
        with self._copy(self._chain[-1], "AXEnabled") as value:
            return self._api.call("CFGetTypeID", value) == self._api.call(
                "CFBooleanGetTypeID"
            ) and bool(self._api.call("CFBooleanGetValue", value))

    def _supported(self) -> bool:
        return self._role(self._chain[-1], "AXCheckBox") and self._enabled()

    def _begin(self) -> None:
        self._calls = 0
        self._validate()

    def trusted(self) -> bool:
        """Check permission without prompting; a loss is permanent."""
        if self._closed or self._denied:
            return False
        if not self._api.call("AXIsProcessTrusted"):
            self._denied = True
            return False
        return True

    def matches(self) -> bool:
        """Check the exact retained chain; never repeat initial selectors."""
        self._begin()
        return self._supported()

    def read_value(self) -> bool | None:
        """Read only a binary checkbox value and revalidate before publishing."""
        self._begin()
        if not self._supported():
            _fail()
        with self._copy(self._chain[-1], "AXValue") as value:
            checked = self._decode(value)
        self._validate()
        if not self._supported():
            _fail()
        return checked

    def _decode(self, value: int) -> bool | None:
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

    def _settable(self) -> bool:
        with self._string("AXValue") as key:
            result = ctypes.c_ubyte()
            self._check(
                self._ipc(
                    "AXUIElementIsAttributeSettable",
                    self._chain[-1],
                    key,
                    ctypes.byref(result),
                )
            )
            return bool(result.value)

    def settable(self) -> bool:
        """Require direct AXValue support on the same live target."""
        self._begin()
        result = self._supported() and self._settable()
        self._validate()
        return result

    def set_value(self, *, desired: bool) -> None:
        """Attempt one setter; every later error has an unknown effect."""
        if type(desired) is not bool:
            _fail()
        self._begin()
        if not self._supported() or not self._settable():
            _fail()
        with self._string("AXValue") as key:
            value = self._api.boolean(value=desired)
            self._validate()
            if not self._supported():
                _fail()
            with self._copy(self._chain[-1], "AXValue") as current:
                if self._decode(current) is None:
                    _fail()
            self._validate()
            if not self._supported():
                _fail()
            if self._calls >= _MAX_CALLS:
                _fail("budget")
            self._calls += 1
            try:
                error = self._api.call(
                    "AXUIElementSetAttributeValue", self._chain[-1], key, value
                )
                if error:
                    _fail("unknown")
                self._validate()
            except Exception:  # noqa: BLE001 -- every failure after invocation has an unknown effect.
                _fail("unknown")

    def close(self) -> None:
        """Release all retained objects; never terminate the external process."""
        self._closed = True
        for ref in reversed(self._chain):
            self._api.call("CFRelease", ref)
        self._chain.clear()
        if self._app:
            self._api.call("CFRelease", self._app)
            self._app = 0


class _AdoptedCheckboxNative(SelectedCheckboxNative):
    """Preserve catalog limit failures only while validating retained adoption."""

    _adopting: bool

    def _process(self) -> tuple[int, int]:
        if self._adopting:
            return self._api.incarnation(self._pid)
        # Once published, retain the previous permanent identity-loss behavior.
        return super()._process()

    def close(self) -> None:
        """Attempt every owned release once, even after an unknown release effect."""
        self._closed = True
        references = [*reversed(self._chain)]
        if self._app:
            references.append(self._app)
        # Remove ownership before FFI: an exception cannot authorize a retry.
        self._chain.clear()
        self._app = 0
        failed = False
        for reference in references:
            try:
                self._api.call("CFRelease", reference)
            except Exception:  # noqa: BLE001 -- drain remaining ownership, hide diagnostics.
                failed = True
        if failed:
            _fail()
