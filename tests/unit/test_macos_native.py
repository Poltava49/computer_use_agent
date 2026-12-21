# Copyright 2026 Computer Use Agent contributors

import ctypes
from typing import cast
from unittest.mock import MagicMock

import pytest

from computer_use_agent.macos_native import NativeBridge, _Libraries


def test_platform_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("computer_use_agent.macos_native.sys.platform", "linux")
    with pytest.raises(OSError, match="unsupported"):
        NativeBridge(1, "nonce")


class FakeAPI:
    def __init__(self) -> None:
        self.values: dict[int, object] = {1: "app", 2: "window", 3: "element"}
        self.attrs: dict[tuple[int, str], object] = {
            (1, "AXWindows"): [2],
            (2, "AXChildren"): [3],
            (2, "AXIdentifier"): "nonce:window",
            (3, "AXParent"): 2,
            (3, "AXWindow"): 2,
            (3, "AXIdentifier"): "nonce:checkbox",
            (3, "AXRole"): "AXCheckBox",
            (3, "AXEnabled"): True,
            (3, "AXValue"): False,
        }
        self.next = 100
        self.releases: list[int] = []
        self.sets = 0
        self.writable = True
        self.error = 0
        self.permission = True

    def allocate(self, value: object) -> int:
        self.next += 1
        self.values[self.next] = value
        return self.next

    def boolean(self, *, value: bool) -> int:
        return self.allocate(value)

    def call(self, name: str, *args: object) -> int:  # noqa: C901, PLR0911, PLR0912 -- Explicit fake foreign-function dispatch.
        if name == "AXIsProcessTrusted":
            return int(self.permission)
        if name == "AXUIElementCreateApplication":
            return 1
        if name == "AXUIElementSetMessagingTimeout":
            return 0
        if name == "CFStringCreateWithCString":
            return self.allocate(cast("bytes", args[1]).decode())
        if name == "CFRelease":
            self.releases.append(cast("int", args[0]))
            return 0
        if name == "CFRetain":
            return cast("int", args[0])
        if name == "CFEqual":
            return int(
                args[0] == args[1]
                or self.values.get(cast("int", args[0]))
                == self.values.get(cast("int", args[1]))
            )
        types = {
            "CFArrayGetTypeID": 10,
            "CFBooleanGetTypeID": 11,
            "CFNumberGetTypeID": 12,
            "AXUIElementGetTypeID": 13,
        }
        if name in types:
            return types[name]
        if name == "CFGetTypeID":
            reference = cast("int", args[0])
            value = self.values[reference]
            if reference in (1, 2, 3):
                return 13
            return (
                10
                if isinstance(value, list)
                else 11
                if type(value) is bool
                else 12
                if isinstance(value, (int, float))
                else 14
            )
        if name == "CFArrayGetCount":
            return len(cast("list[int]", self.values[cast("int", args[0])]))
        if name == "CFArrayGetValueAtIndex":
            return cast("list[int]", self.values[cast("int", args[0])])[
                cast("int", args[1])
            ]
        if name == "AXUIElementCopyAttributeValue":
            value = self.attrs[
                (cast("int", args[0]), cast("str", self.values[cast("int", args[1])]))
            ]
            reference = (
                cast("int", value)
                if cast("str", self.values[cast("int", args[1])])
                in {"AXParent", "AXWindow"}
                else self.allocate(value)
            )
            ctypes.cast(
                cast("ctypes.c_void_p", args[2]), ctypes.POINTER(ctypes.c_void_p)
            ).contents.value = reference
            return 0
        if name == "CFBooleanGetValue":
            return int(cast("bool", self.values[cast("int", args[0])]))
        if name == "CFNumberIsFloatType":
            return int(type(self.values[cast("int", args[0])]) is float)
        if name == "CFNumberGetValue":
            ctypes.cast(
                cast("ctypes.c_void_p", args[2]), ctypes.POINTER(ctypes.c_int64)
            ).contents.value = cast("int", self.values[cast("int", args[0])])
            return 1
        if name == "AXUIElementIsAttributeSettable":
            ctypes.cast(
                cast("ctypes.c_void_p", args[2]), ctypes.POINTER(ctypes.c_ubyte)
            ).contents.value = self.writable
            return 0
        if name == "AXUIElementSetAttributeValue":
            self.sets += 1
            self.attrs[(3, "AXValue")] = self.values[cast("int", args[2])]
            return self.error
        raise AssertionError(name)


def test_exact_refs_and_setter() -> None:
    api = FakeAPI()
    native = NativeBridge(42, "nonce", api=api)
    assert native.matches()
    assert native.settable()
    assert native.read_value() is False
    native.set_value(desired=True)
    assert api.sets == 1
    assert native.read_value() is True
    api.attrs[(3, "AXIdentifier")] = "foreign"
    assert not native.matches()
    native.close()
    assert not native.matches()
    assert {1, 2, 3}.issubset(api.releases)
    native.close()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, True),
        (False, False),
        (0, False),
        (1, True),
        (2, None),
        (1.0, None),
        ("true", None),
    ],
)
def test_strict_value(value: object, expected: object) -> None:
    api = FakeAPI()
    native = NativeBridge(42, "nonce", api=api)
    api.attrs[(3, "AXValue")] = value
    assert native.read_value() is expected
    native.close()


def test_failure_and_budget() -> None:
    api = FakeAPI()
    native = NativeBridge(42, "nonce", api=api)
    api.writable = False
    assert not native.settable()
    api.error = 1
    with pytest.raises(OSError, match="unknown"):
        native.set_value(desired=True)
    assert api.sets == 1
    for _ in range(32):
        try:
            native.read_value()
        except OSError:
            break
    with pytest.raises(OSError, match="unsupported"):
        native.set_value(desired=True)
    assert api.sets == 1
    native.close()


def test_selection_failure_cleanup() -> None:
    api = FakeAPI()
    api.attrs[(2, "AXChildren")] = []
    with pytest.raises(OSError, match="unsupported"):
        NativeBridge(42, "nonce", api=api)
    assert 1 in api.releases
    assert {1, 2}.issubset(api.releases)
    api.permission = False
    with pytest.raises(OSError, match="denied"):
        NativeBridge(42, "nonce", api=api)


@pytest.mark.parametrize(
    ("attribute", "value"),
    [
        ("AXWindows", []),
        ("AXChildren", [3] * 17),
        ("AXIdentifier", "wrong"),
        ("AXRole", "AXButton"),
        ("AXEnabled", False),
    ],
)
def test_invalid_target(attribute: str, value: object) -> None:
    api = FakeAPI()
    target = 1 if attribute == "AXWindows" else 2 if attribute == "AXChildren" else 3
    api.attrs[(target, attribute)] = value
    with pytest.raises(OSError, match="unsupported"):
        NativeBridge(42, "nonce", api=api)
    assert 1 in api.releases


def test_library_declarations(monkeypatch: pytest.MonkeyPatch) -> None:
    library = MagicMock()
    monkeypatch.setattr(ctypes, "CDLL", lambda _path: library)
    api = _Libraries()
    library.AXIsProcessTrusted.return_value = 1
    assert api.call("AXIsProcessTrusted") == 1
    assert library.AXUIElementCopyAttributeValue.restype is ctypes.c_int
    assert library.AXUIElementCopyAttributeValue.argtypes == [ctypes.c_void_p] * 3


@pytest.mark.parametrize(
    ("target", "attribute", "value"),
    [
        (1, "AXWindows", []),
        (1, "AXWindows", [0]),
        (1, "AXWindows", [999]),
        (2, "AXChildren", []),
        (2, "AXChildren", [0]),
        (2, "AXChildren", [999]),
        (2, "AXIdentifier", "wrong:window"),
        (3, "AXIdentifier", "wrong:checkbox"),
    ],
)
def test_live_membership(target: int, attribute: str, value: object) -> None:
    api = FakeAPI()
    native = NativeBridge(42, "nonce", api=api)
    api.values[999] = "not-an-AX-object"
    api.attrs[(target, attribute)] = value
    assert not native.matches()
    native.close()


class FaultAPI(FakeAPI):
    copy_error = False
    number_error = False

    def call(self, name: str, *args: object) -> int:
        result = super().call(name, *args)
        if name == "AXUIElementCopyAttributeValue" and self.copy_error:
            return 1
        if name == "CFNumberGetValue" and self.number_error:
            return 0
        return result


def test_failed_copy_releases_output() -> None:
    api = FaultAPI()
    native = NativeBridge(42, "nonce", api=api)
    api.copy_error = True
    with pytest.raises(OSError, match="unsupported"):
        native.read_value()
    assert api.next in api.releases
    native.close()


def test_failed_number_conversion() -> None:
    api = FaultAPI()
    native = NativeBridge(42, "nonce", api=api)
    api.attrs[(3, "AXValue")] = 1
    api.number_error = True
    assert native.read_value() is None
    native.close()
