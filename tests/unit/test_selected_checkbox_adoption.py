# Copyright 2026 Computer Use Agent contributors
import ctypes
from typing import cast

import pytest

from computer_use_agent.execution import TargetChangedError
from computer_use_agent.selected_checkbox_native import (
    SelectedCheckboxNative,
)
from computer_use_agent.window_contracts import WindowReadError

_PID = 42
_TIMEOUT = 0.1
_TWO_OWNERS = 2


class ReadAPI:
    def __init__(self) -> None:
        self.values: dict[int, object] = {1: "app", 2: "window", 3: "button"}
        self.elements = {1, 2, 3}
        self.attrs: dict[tuple[int, str], object] = {
            (1, "AXWindows"): [2],
            (2, "AXRole"): "AXWindow",
            (2, "AXChildren"): [3],
            (2, "AXEnabled"): True,
            (3, "AXRole"): "AXButton",
            (3, "AXWindow"): 2,
            (3, "AXEnabled"): True,
        }
        self.refs: dict[int, int] = {}
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.generation = (100, 1)
        self.permission = True
        self.next = 100
        self.error = 0
        self.fail_attribute = ""
        self.pid_override: dict[int, int] = {}

    def own(self, ref: int) -> int:
        self.refs[ref] = self.refs.get(ref, 0) + 1
        return ref

    def allocate(self, value: object) -> int:
        self.next += 1
        self.values[self.next] = value
        return self.own(self.next)

    def incarnation(self, pid: int) -> tuple[int, int]:
        assert pid == _PID
        return self.generation

    def output(self, pointer: object, value: int, kind: type = ctypes.c_void_p) -> None:
        pointer = cast("ctypes.c_void_p", pointer)
        if kind is ctypes.c_void_p:
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p)).contents.value = value
        elif kind is ctypes.c_int:
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_int)).contents.value = value
        else:
            ctypes.cast(pointer, ctypes.POINTER(ctypes.c_long)).contents.value = value

    def call(self, name: str, *args: object) -> int:  # noqa: C901, PLR0911, PLR0912 -- Exhaustive fake FFI dispatch.
        self.calls.append((name, args))
        ref = cast("int", args[0]) if args else 0
        if name == "AXIsProcessTrusted":
            return int(self.permission)
        if name == "AXUIElementCreateApplication":
            return self.own(1)
        if name == "CFRelease":
            self.refs[ref] -= 1
            assert self.refs[ref] >= 0
            return 0
        if name == "CFRetain":
            return self.own(ref)
        if name == "CFEqual":
            return int(self.values[ref] == self.values[cast("int", args[1])])
        if name == "CFStringCreateWithCString":
            return self.allocate(cast("bytes", args[1]).decode())
        types = {
            "CFArrayGetTypeID": 10,
            "CFStringGetTypeID": 11,
            "CFBooleanGetTypeID": 12,
            "AXUIElementGetTypeID": 13,
        }
        if name in types:
            return types[name]
        if name == "CFGetTypeID":
            value = self.values[ref]
            return (
                13
                if ref in self.elements
                else 10
                if isinstance(value, list)
                else 12
                if type(value) is bool
                else 11
                if isinstance(value, str)
                else 14
            )
        if name == "CFBooleanGetValue":
            return int(cast("bool", self.values[ref]))
        if name == "CFArrayGetCount":
            return len(cast("list[int]", self.values[ref]))
        if name == "CFArrayGetValueAtIndex":
            return cast("list[int]", self.values[ref])[cast("int", args[1])]
        if name == "AXUIElementSetMessagingTimeout":
            assert args[1] == _TIMEOUT
            return self.error
        if name == "AXUIElementGetPid":
            self.output(args[1], self.pid_override.get(ref, _PID), ctypes.c_int)
            return self.error
        attribute = cast("str", self.values[cast("int", args[1])])
        assert attribute in {
            "AXWindows",
            "AXChildren",
            "AXRole",
            "AXEnabled",
            "AXWindow",
        }
        if (ref, attribute) not in self.attrs:
            return -25205
        value = self.attrs[ref, attribute]
        if name == "AXUIElementGetAttributeValueCount":
            self.output(args[2], len(cast("list[int]", value)), ctypes.c_long)
        elif name == "AXUIElementCopyAttributeValues":
            assert args[2] == 0
            self.output(
                args[4], self.allocate(cast("list[int]", value)[: cast("int", args[3])])
            )
        elif name == "AXUIElementCopyAttributeValue":
            assert attribute not in {"AXChildren", "AXWindows"}
            self.output(
                args[2],
                self.own(cast("int", value))
                if attribute == "AXWindow"
                else self.allocate(value),
            )
        else:
            raise AssertionError(name)
        return -25204 if attribute == self.fail_attribute else self.error


class FakeAPI(ReadAPI):
    def __init__(self) -> None:
        super().__init__()
        self.elements.add(4)
        self.values[4] = "group"
        self.attrs.update(
            {
                (2, "AXChildren"): [4],
                (4, "AXChildren"): [3],
                (4, "AXParent"): 2,
                (4, "AXWindow"): 2,
                (3, "AXParent"): 4,
                (3, "AXRole"): "AXCheckBox",
                (3, "AXValue"): False,
            }
        )
        self.writes = 0
        self.setter_error = 0
        self.writable = True

    def boolean(self, *, value: bool) -> int:
        # Borrowed constants, as in CoreFoundation; no owned reference is created.
        ref = 90 if value else 91
        self.values[ref] = value
        return ref

    def call(self, name: str, *args: object) -> int:  # noqa: PLR0911 -- Explicit fake foreign-function dispatch.
        ref = cast("int", args[0]) if args else 0
        if name == "CFNumberGetTypeID":
            return 14
        if name == "CFNumberIsFloatType":
            return int(type(self.values[ref]) is float)
        if name == "CFNumberGetValue":
            ctypes.cast(
                cast("ctypes.c_void_p", args[2]), ctypes.POINTER(ctypes.c_int64)
            ).contents.value = cast("int", self.values[ref])
            return 1
        if name.startswith("AXUIElement") and len(args) > 1:
            attribute = self.values.get(cast("int", args[1]))
            if name == "AXUIElementIsAttributeSettable":
                ctypes.cast(
                    cast("ctypes.c_void_p", args[2]), ctypes.POINTER(ctypes.c_ubyte)
                ).contents.value = self.writable
                return self.error
            if name == "AXUIElementSetAttributeValue":
                assert attribute == "AXValue"
                self.writes += 1
                self.attrs[ref, "AXValue"] = self.values[cast("int", args[2])]
                return self.setter_error
            if name == "AXUIElementCopyAttributeValue" and attribute in {
                "AXValue",
                "AXParent",
            }:
                value = self.attrs[ref, attribute]
                output = (
                    self.own(cast("int", value))
                    if attribute == "AXParent"
                    else self.allocate(value)
                )
                self.output(args[2], output)
                return -25204 if attribute == self.fail_attribute else self.error
        return super().call(name, *args)


class AdoptionAPI(FakeAPI):
    def __init__(self) -> None:
        super().__init__()
        self.retains = 0
        self.fail_retain = 0
        self.fail_timeout = 0
        self.incarnation_calls = 0
        for ref in (1, 2, 4, 3):
            self.own(ref)

    def incarnation(self, pid: int) -> tuple[int, int]:
        self.incarnation_calls += 1
        return super().incarnation(pid)

    def call(self, name: str, *args: object) -> int:
        if name == "AXUIElementCreateApplication":
            message = "application rediscovery forbidden"
            raise AssertionError(message)
        if name == "CFRetain":
            self.retains += 1
            if self.retains == self.fail_retain:
                return 0
        if name == "AXUIElementSetMessagingTimeout" and args[0] == self.fail_timeout:
            return -25204
        if (
            name == "AXUIElementCopyAttributeValue"
            and self.values[cast("int", args[1])] == "AXValue"
        ):
            message = "value read before adoption forbidden"
            raise AssertionError(message)
        return super().call(name, *args)


def adopt(api: AdoptionAPI) -> SelectedCheckboxNative:
    return SelectedCheckboxNative._adopt_retained(  # noqa: SLF001 -- trusted internal handoff contract.
        pid=42, incarnation=(100, 1), app=1, chain=(2, 4, 3), api=api
    )


def borrowed_refs_preserved(api: AdoptionAPI) -> None:
    assert all(api.refs[ref] == 1 for ref in (1, 2, 4, 3))
    assert all(value == 0 for ref, value in api.refs.items() if ref not in (1, 2, 4, 3))


def test_adoption_owns_independent_refs_without_rediscovery_or_value_read() -> None:
    api = AdoptionAPI()
    native = adopt(api)
    assert all(api.refs[ref] == _TWO_OWNERS for ref in (1, 2, 4, 3))
    assert native.trusted()
    assert native.matches()
    assert api.writes == 0
    native.close()
    native.close()
    borrowed_refs_preserved(api)


@pytest.mark.parametrize("position", [1, 2, 3, 4])
def test_partial_retain_failure_preserves_catalog_refs(position: int) -> None:
    api = AdoptionAPI()
    api.fail_retain = position
    with pytest.raises(OSError, match="unsupported"):
        adopt(api)
    borrowed_refs_preserved(api)


@pytest.mark.parametrize("ref", [1, 2, 4, 3])
def test_timeout_setup_failure_releases_only_owned_refs(ref: int) -> None:
    api = AdoptionAPI()
    api.fail_timeout = ref
    with pytest.raises(OSError, match=r"denied|target_changed|unsupported|budget"):
        adopt(api)
    borrowed_refs_preserved(api)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("pid", True),
        ("pid", 0),
        ("pid", 2147483648),
        ("incarnation", (True, 1)),
        ("incarnation", (0, 0)),
        ("incarnation", (100, -1)),
        ("incarnation", (100, 1000000)),
        ("incarnation", [100, 1]),
        ("app", True),
        ("app", 0),
        ("chain", (2,)),
        ("chain", (2, 4, 3, 5, 6, 7)),
        ("chain", (2, True)),
        ("chain", (2, 0)),
        ("chain", [2, 3]),
        ("chain", (2, 2)),
    ],
)
def test_invalid_adoption_has_no_ffi(field: str, value: object) -> None:
    api = AdoptionAPI()
    arguments: dict[str, object] = {
        "pid": 42,
        "incarnation": (100, 1),
        "app": 1,
        "chain": (2, 4, 3),
        "api": api,
    }
    arguments[field] = value
    with pytest.raises(OSError, match=r"denied|target_changed|unsupported|budget"):
        SelectedCheckboxNative._adopt_retained(**arguments)  # type: ignore[arg-type] # noqa: SLF001 -- runtime type gate.
    assert not api.calls
    assert api.incarnation_calls == 0
    borrowed_refs_preserved(api)


@pytest.mark.parametrize(
    "fault",
    [
        "denied",
        "incarnation",
        "window",
        "ancestor",
        "checkbox",
        "parent",
        "pid",
        "role",
        "disabled",
    ],
)
def test_adoption_revalidates_exact_identity_and_support(fault: str) -> None:
    api = AdoptionAPI()
    if fault == "denied":
        api.permission = False
    elif fault == "incarnation":
        api.generation = (101, 1)
    elif fault == "window":
        api.attrs[1, "AXWindows"] = []
    elif fault == "ancestor":
        api.attrs[2, "AXChildren"] = []
    elif fault == "checkbox":
        api.attrs[4, "AXChildren"] = []
    elif fault == "parent":
        api.attrs[3, "AXParent"] = 2
    elif fault == "pid":
        api.pid_override[3] = 43
    elif fault == "role":
        api.attrs[3, "AXRole"] = "AXButton"
    elif fault == "disabled":
        api.attrs[3, "AXEnabled"] = False
    with pytest.raises(OSError, match=r"denied|target_changed|unsupported|budget"):
        adopt(api)
    borrowed_refs_preserved(api)
    assert api.writes == 0


def test_reordering_preserves_retained_checkbox() -> None:
    api = AdoptionAPI()
    api.elements.add(5)
    api.values[5] = "sibling"
    api.attrs[4, "AXChildren"] = [5, 3]
    native = adopt(api)
    assert native.matches()
    native.close()
    borrowed_refs_preserved(api)


def test_unexpected_partial_adoption_error_is_sanitized_and_balanced() -> None:
    class FailingAPI(AdoptionAPI):
        def call(self, name: str, *args: object) -> int:
            if name == "CFRetain" and args[0] == 4:  # noqa: PLR2004 -- retained ancestor.
                message = "SECRET path title"
                raise RuntimeError(message)
            return super().call(name, *args)

    api = FailingAPI()
    with pytest.raises(OSError, match="unsupported") as error:
        adopt(api)
    assert "SECRET" not in str(error.value)
    assert error.value.__suppress_context__
    borrowed_refs_preserved(api)


def test_aliased_chain_refs_are_rejected_without_releasing_borrowed_refs() -> None:
    api = AdoptionAPI()
    api.values[4] = api.values[2]
    with pytest.raises(TargetChangedError, match="target_changed"):
        adopt(api)
    borrowed_refs_preserved(api)


def test_identity_loss_during_enabled_check_prevents_publication() -> None:
    class ChangedAPI(AdoptionAPI):
        def call(self, name: str, *args: object) -> int:
            if name == "CFBooleanGetValue":
                self.generation = (101, 1)
            return super().call(name, *args)

    api = ChangedAPI()
    with pytest.raises(TargetChangedError, match="target_changed"):
        adopt(api)
    borrowed_refs_preserved(api)


@pytest.mark.parametrize("reason", ["budget", "timeout"])
def test_catalog_api_limit_is_preserved_and_owned_refs_released(reason: str) -> None:
    class LimitedAPI(AdoptionAPI):
        def call(self, name: str, *args: object) -> int:
            if name == "AXUIElementSetMessagingTimeout":
                raise WindowReadError(reason)
            return super().call(name, *args)

    api = LimitedAPI()
    with pytest.raises(WindowReadError) as error:
        adopt(api)
    assert error.value.reason == reason
    borrowed_refs_preserved(api)


@pytest.mark.parametrize(
    "reason", ["timeout", "budget", "denied", "closed", "unsupported"]
)
@pytest.mark.parametrize("failure_call", [1, 2, 3])
def test_adoption_incarnation_error_preserves_reason_and_refs(
    reason: str, failure_call: int
) -> None:
    class LimitedProcessAPI(AdoptionAPI):
        def incarnation(self, pid: int) -> tuple[int, int]:
            value = super().incarnation(pid)
            if self.incarnation_calls == failure_call:
                raise WindowReadError(reason)
            return value

    api = LimitedProcessAPI()
    with pytest.raises(WindowReadError) as error:
        adopt(api)
    assert error.value.reason == reason
    borrowed_refs_preserved(api)
    assert api.writes == 0


def test_published_adoption_keeps_previous_revocation_semantics() -> None:
    class ProcessAPI(AdoptionAPI):
        fail = False

        def incarnation(self, pid: int) -> tuple[int, int]:
            if self.fail:
                reason = "unsupported"
                raise WindowReadError(reason)
            return super().incarnation(pid)

    api = ProcessAPI()
    native = adopt(api)
    api.fail = True
    with pytest.raises(TargetChangedError, match="target_changed"):
        native.matches()
    api.fail = False
    with pytest.raises(TargetChangedError, match="target_changed"):
        native.matches()
    native.close()
    borrowed_refs_preserved(api)


def test_adopted_close_drains_once_after_release_effect_and_sanitizes() -> None:
    class ReleaseAPI(AdoptionAPI):
        failing = False

        def call(self, name: str, *args: object) -> int:
            result = super().call(name, *args)
            if self.failing and name == "CFRelease" and args[0] == 3:  # noqa: PLR2004 -- first released leaf.
                message = "SECRET CFRelease path"
                raise RuntimeError(message)
            return result

    api = ReleaseAPI()
    native = adopt(api)
    api.calls.clear()
    api.failing = True
    with pytest.raises(OSError, match="unsupported") as error:
        native.close()
    assert "SECRET" not in str(error.value)
    assert error.value.__suppress_context__
    native.close()
    assert [args[0] for name, args in api.calls if name == "CFRelease"] == [3, 4, 2, 1]
    borrowed_refs_preserved(api)


def test_partial_adoption_cleanup_drains_once_after_release_exception() -> None:
    class PartialAPI(AdoptionAPI):
        def call(self, name: str, *args: object) -> int:
            result = super().call(name, *args)
            if name == "CFRelease" and args[0] == 4:  # noqa: PLR2004 -- last successfully retained ancestor.
                message = "SECRET cleanup path"
                raise RuntimeError(message)
            return result

    api = PartialAPI()
    api.fail_retain = 4
    with pytest.raises(OSError, match="unsupported") as error:
        adopt(api)
    assert "SECRET" not in str(error.value)
    assert [args[0] for name, args in api.calls if name == "CFRelease"] == [4, 2, 1]
    borrowed_refs_preserved(api)
