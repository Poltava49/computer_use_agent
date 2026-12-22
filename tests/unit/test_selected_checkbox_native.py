# Copyright 2026 Computer Use Agent contributors
import ctypes
from typing import cast
from unittest.mock import MagicMock

import pytest

from computer_use_agent.execution import TargetChangedError
from computer_use_agent.selected_checkbox_native import (
    SelectedCheckboxNative,
    _Libraries,
)
from tests.unit.test_window_native import FakeAPI as ReadAPI

_ANCESTOR = 4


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


def test_exact_chain_write_and_cleanup() -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    assert native.trusted()
    assert native.matches()
    assert native.settable()
    assert native.read_value() is False
    native.set_value(desired=True)
    assert native.read_value() is True
    assert api.writes == 1
    native.close()
    native.close()
    assert not any(api.refs.values())


@pytest.mark.parametrize("path", [(), (True,), (-1,), (16,), (0, 0, 0, 0, 0)])
def test_bad_path_no_native_io(path: tuple[int, ...]) -> None:
    api = FakeAPI()
    with pytest.raises(OSError, match="unsupported"):
        SelectedCheckboxNative(42, 0, path, consent=True, api=api)
    assert not api.calls


def test_reorder_preserves_exact_target() -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.elements.add(5)
    api.values[5] = "sibling"
    api.attrs[4, "AXChildren"] = [5, 3]
    assert native.matches()
    native.set_value(desired=True)
    assert api.attrs[3, "AXValue"] is True
    assert (5, "AXValue") not in api.attrs
    native.close()


@pytest.mark.parametrize(
    "target", ["process", "window", "ancestor", "checkbox", "parent", "owner", "pid"]
)
def test_identity_loss_revokes_forever(target: str) -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    if target == "process":
        api.generation = (101, 2)
    elif target == "window":
        api.attrs[1, "AXWindows"] = []
    elif target == "ancestor":
        api.attrs[2, "AXChildren"] = []
    elif target == "checkbox":
        api.attrs[4, "AXChildren"] = []
    elif target == "parent":
        api.attrs[3, "AXParent"] = 2
    elif target == "owner":
        api.attrs[3, "AXWindow"] = 4
    else:
        api.pid_override[3] = 43
    with pytest.raises(TargetChangedError):
        native.matches()
    api.generation = (100, 1)
    api.attrs[1, "AXWindows"] = [2]
    api.attrs[2, "AXChildren"] = [4]
    api.attrs[4, "AXChildren"] = [3]
    api.attrs[3, "AXParent"] = 4
    api.attrs[3, "AXWindow"] = 2
    api.pid_override.clear()
    with pytest.raises(TargetChangedError):
        native.set_value(desired=True)
    assert not api.writes
    native.close()


@pytest.mark.parametrize("foreign", [2, 4])
def test_foreign_object_rejected_before_child_traversal(foreign: int) -> None:
    api = FakeAPI()
    api.pid_override[foreign] = 43
    with pytest.raises(TargetChangedError):
        SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    assert not any(
        name == "AXUIElementGetAttributeValueCount" and args[0] == foreign
        for name, args in api.calls
    )
    assert not any(api.refs.values())


def test_read_revalidates_after_value() -> None:
    class ChangedAPI(FakeAPI):
        def call(self, name: str, *args: object) -> int:
            result = super().call(name, *args)
            if (
                name == "AXUIElementCopyAttributeValue"
                and self.values.get(cast("int", args[1])) == "AXValue"
            ):
                self.generation = (101, 2)
            return result

    api = ChangedAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    with pytest.raises(TargetChangedError):
        native.read_value()
    native.close()
    assert not any(api.refs.values())


def test_permission_revoke_is_permanent() -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.permission = False
    assert not native.trusted()
    api.permission = True
    assert not native.trusted()
    with pytest.raises(OSError, match="denied"):
        native.set_value(desired=True)
    native.close()
    assert not any(api.refs.values())


@pytest.mark.parametrize("kind", ["too_many", "ambiguous", "cycle", "role", "short"])
def test_unsafe_chain_rejected_and_released(kind: str) -> None:
    class ShortAPI(FakeAPI):
        def call(self, name: str, *args: object) -> int:
            if (
                kind == "short"
                and name == "AXUIElementCopyAttributeValues"
                and args[0] == _ANCESTOR
            ):
                self.attrs[4, "AXChildren"] = []
            return super().call(name, *args)

    api = ShortAPI()
    if kind == "too_many":
        api.attrs[4, "AXChildren"] = [3] * 17
    elif kind == "ambiguous":
        api.attrs[4, "AXChildren"] = [3, 3]
    elif kind == "cycle":
        api.attrs[4, "AXChildren"] = [2]
    elif kind == "role":
        api.attrs[3, "AXRole"] = "AXButton"
    expected = TargetChangedError if kind in {"ambiguous", "cycle"} else OSError
    with pytest.raises(expected) as caught:
        SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    if expected is OSError:
        assert str(caught.value) in {"unsupported", "budget"}
    assert not api.writes
    assert not any(api.refs.values())


def test_write_abi_without_loading_frameworks(monkeypatch: pytest.MonkeyPatch) -> None:
    libraries: list[MagicMock] = []

    def load(_path: str) -> MagicMock:
        value = MagicMock()
        libraries.append(value)
        return value

    monkeypatch.setattr(ctypes, "CDLL", load)
    api = _Libraries()
    assert api.ax.AXUIElementSetAttributeValue.argtypes == [ctypes.c_void_p] * 3
    assert api.ax.AXUIElementIsAttributeSettable.argtypes == [ctypes.c_void_p] * 3
    assert "AXUIElementPerformAction" not in libraries[1].__dict__


def test_budget_does_not_invoke_setter(monkeypatch: pytest.MonkeyPatch) -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    monkeypatch.setattr("computer_use_agent.selected_checkbox_native._MAX_CALLS", 1)
    with pytest.raises(OSError, match="budget"):
        native.set_value(desired=True)
    assert not api.writes
    native.close()


def test_target_loss_after_setter_is_unknown_and_revokes() -> None:
    class ChangedAPI(FakeAPI):
        def call(self, name: str, *args: object) -> int:
            result = super().call(name, *args)
            if name == "AXUIElementSetAttributeValue":
                self.generation = (101, 2)
            return result

    api = ChangedAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    with pytest.raises(OSError, match="unknown"):
        native.set_value(desired=True)
    assert api.writes == 1
    api.generation = (100, 1)
    with pytest.raises(TargetChangedError, match="target_changed"):
        native.set_value(desired=True)
    assert api.writes == 1
    native.close()
    assert not any(api.refs.values())


@pytest.mark.parametrize(
    ("pid", "index", "consent"),
    [
        (True, 0, True),
        (0, 0, True),
        (2147483648, 0, True),
        (42, True, True),
        (42, 64, True),
        (42, 0, False),
    ],
)
def test_other_bad_selectors_before_io(pid: int, index: int, *, consent: bool) -> None:
    api = FakeAPI()
    with pytest.raises(OSError, match="unsupported"):
        SelectedCheckboxNative(pid, index, (0,), consent=consent, api=api)
    assert not api.calls


def test_platform_before_native_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "computer_use_agent.selected_checkbox_native.sys.platform", "linux"
    )
    with pytest.raises(OSError, match="unsupported"):
        SelectedCheckboxNative(42, 0, (0,), consent=True)


def test_error_with_allocated_value_frees_reference() -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.fail_attribute = "AXValue"
    with pytest.raises(OSError, match="unsupported"):
        native.read_value()
    native.close()
    assert not any(api.refs.values())
    assert not any(api.refs.values())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (True, True),
        (False, False),
        (0, False),
        (1, True),
        (2, None),
        (0.0, None),
        (1.0, None),
        ("private", None),
    ],
)
def test_strict_value(value: object, *, expected: bool | None) -> None:
    api = FakeAPI()
    api.attrs[3, "AXValue"] = value
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    assert native.read_value() is expected
    native.close()


def test_unknown_effect_never_retries() -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.setter_error = -25204
    with pytest.raises(OSError, match="unknown"):
        native.set_value(desired=True)
    assert api.attrs[3, "AXValue"] is True
    assert api.writes == 1
    native.close()


def test_disabled_and_readonly_never_write() -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.attrs[3, "AXEnabled"] = False
    assert not native.matches()
    with pytest.raises(OSError, match="unsupported"):
        native.set_value(desired=True)
    api.attrs[3, "AXEnabled"] = True
    api.writable = False
    assert not native.settable()
    with pytest.raises(OSError, match="unsupported"):
        native.set_value(desired=True)
    assert not api.writes
    native.close()


@pytest.mark.parametrize("value", [2, -1, 0.0, 1.0, "private"])
def test_write_rejects_nonbinary_current_value(value: object) -> None:
    api = FakeAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.attrs[3, "AXValue"] = value
    with pytest.raises(OSError, match="unsupported"):
        native.set_value(desired=True)
    assert not api.writes
    native.close()
    assert not any(api.refs.values())


def test_write_rejects_failed_number_conversion() -> None:
    class FailedConversionAPI(FakeAPI):
        def call(self, name: str, *args: object) -> int:
            if name == "CFNumberGetValue":
                return 0
            return super().call(name, *args)

    api = FailedConversionAPI()
    native = SelectedCheckboxNative(42, 0, (0, 0), consent=True, api=api)
    api.attrs[3, "AXValue"] = 1
    with pytest.raises(OSError, match="unsupported"):
        native.set_value(desired=False)
    assert not api.writes
    native.close()
    assert not any(api.refs.values())
