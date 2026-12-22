# Copyright 2026 Computer Use Agent contributors

import ctypes
from typing import cast
from unittest.mock import MagicMock

import pytest

from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_native import (
    NativeWindowReader,
    _Libraries,
    _ProcBSDInfo,
)

_PID = 42
_WINDOW = 2
_TIMEOUT = 0.1
_CHILD_LIMIT = 16
_EXPECTED_NODES = 2
_BEFORE_FINAL_VALIDATION = 3


class FakeAPI:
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


def test_read_only_tree_and_cleanup() -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    tree = reader.read()
    assert [(n.role, n.parent, n.index, n.enabled) for n in tree.nodes] == [
        ("window", None, 0, True),
        ("button", 0, 0, True),
    ]
    assert not tree.truncated
    assert not hasattr(reader, "set_value")
    assert not hasattr(reader, "perform_action")
    reader.close()
    reader.close()
    assert not any(api.refs.values())
    with pytest.raises(WindowReadError, match="closed"):
        reader.read()


@pytest.mark.parametrize(
    ("pid", "index", "consent"),
    [
        (True, 0, True),
        (0, 0, True),
        (42, True, True),
        (42, 64, True),
        (42, -1, True),
        (42, 0, False),
    ],
)
def test_invalid_local_selection_has_no_io(
    pid: int, index: int, *, consent: bool
) -> None:
    api = FakeAPI()
    with pytest.raises(WindowReadError):
        NativeWindowReader(pid, index, consent=consent, api=api)
    assert not api.calls


def test_platform_rejected_before_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("computer_use_agent.window_native.sys.platform", "linux")
    with pytest.raises(WindowReadError, match="unsupported"):
        NativeWindowReader(42, 0, consent=True)


@pytest.mark.parametrize("change", ["process", "window", "permission"])
def test_identity_loss_revokes_forever(change: str) -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    if change == "process":
        api.generation = (101, 2)
    elif change == "window":
        api.attrs[1, "AXWindows"] = []
    else:
        api.permission = False
    with pytest.raises(WindowReadError):
        reader.read()
    api.generation, api.permission = (100, 1), True
    api.attrs[1, "AXWindows"] = [2]
    with pytest.raises(WindowReadError):
        reader.read()
    reader.close()
    assert not any(api.refs.values())


def test_window_order_does_not_change_selection() -> None:
    api = FakeAPI()
    api.elements.add(4)
    api.values[4] = "another window"
    api.attrs[1, "AXWindows"] = [4, 2]
    reader = NativeWindowReader(42, 1, consent=True, api=api)
    api.attrs[1, "AXWindows"] = [2, 4]
    assert len(reader.read().nodes) == _EXPECTED_NODES
    reader.close()


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("AXTextField", "text_field"),
        ("AXSecureTextField", "text_field"),
        ("AXCheckBox", "checkbox"),
        ("AXGroup", "group"),
        ("AXUnknown", "other"),
    ],
)
def test_roles_and_no_field_descendants(role: str, expected: str) -> None:
    api = FakeAPI()
    api.attrs[3, "AXRole"] = role
    api.attrs[3, "AXEnabled"] = 1
    api.attrs[3, "AXChildren"] = [2]
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    tree = reader.read()
    assert tree.nodes[1].role == expected
    assert tree.nodes[1].enabled is None
    assert tree.truncated is (expected != "text_field")
    reader.close()


def test_children_limit_and_duplicate_cycle() -> None:
    api = FakeAPI()
    api.attrs[2, "AXChildren"] = [3] * 20
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    tree = reader.read()
    assert len(tree.nodes) == _EXPECTED_NODES
    assert tree.truncated
    assert all(
        cast("int", args[3]) <= _CHILD_LIMIT
        for name, args in api.calls
        if name == "AXUIElementCopyAttributeValues"
        and api.values[cast("int", args[1])] == "AXChildren"
    )
    reader.close()
    assert not any(api.refs.values())


def test_ipc_error_discards_snapshot_and_releases() -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    api.error = -25204
    with pytest.raises(WindowReadError):
        reader.read()
    reader.close()
    assert not any(api.refs.values())


def test_public_libproc_layout() -> None:
    assert (
        ctypes.sizeof(_ProcBSDInfo),
        _ProcBSDInfo.pbi_start_tvsec.offset,
        _ProcBSDInfo.pbi_start_tvusec.offset,
    ) == (136, 120, 128)
    assert not hasattr(_Libraries, "set_value")


def test_native_abi_is_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    libraries: list[MagicMock] = []

    def load(_path: str) -> MagicMock:
        library = MagicMock()
        libraries.append(library)
        return library

    monkeypatch.setattr(ctypes, "CDLL", load)
    api = _Libraries()
    assert api.ax.AXUIElementCopyAttributeValues.argtypes == [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_long,
        ctypes.c_long,
        ctypes.c_void_p,
    ]
    assert api.proc.proc_pidinfo.argtypes == [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.c_int,
    ]
    assert "AXUIElementSetAttributeValue" not in api.ax.__dict__
    assert "AXUIElementPerformAction" not in api.ax.__dict__
    libraries[0].CFRelease.return_value = None
    assert api.call("CFRelease", 1) == 0

    def pidinfo(
        pid: int, flavor: int, argument: int, pointer: object, size: int
    ) -> int:
        assert (pid, flavor, argument, size) == (_PID, 3, 0, 136)
        info = ctypes.cast(
            cast("ctypes.c_void_p", pointer), ctypes.POINTER(_ProcBSDInfo)
        ).contents
        info.pbi_pid, info.pbi_status = _PID, 2
        info.pbi_start_tvsec, info.pbi_start_tvusec = 123, 456
        return size

    libraries[2].proc_pidinfo.side_effect = pidinfo
    assert api.incarnation(_PID) == (123, 456)
    libraries[2].proc_pidinfo.side_effect = None
    libraries[2].proc_pidinfo.return_value = 0
    with pytest.raises(WindowReadError, match="target_changed"):
        api.incarnation(_PID)


def test_depth_limit() -> None:
    api = FakeAPI()
    for ref in range(3, 10):
        api.elements.add(ref)
        api.values[ref] = f"element{ref}"
        api.attrs[ref, "AXRole"] = "AXGroup"
        api.attrs[ref, "AXWindow"] = 2
        api.attrs[ref, "AXChildren"] = [ref + 1]
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    tree = reader.read()
    assert len(tree.nodes) == len(range(5))
    assert tree.truncated
    reader.close()
    assert not any(api.refs.values())


def test_node_limit() -> None:
    api = FakeAPI()
    api.attrs[2, "AXChildren"] = list(range(10, 26))
    for group in range(10, 26):
        api.elements.add(group)
        api.values[group] = f"group{group}"
        api.attrs[group, "AXRole"] = "AXGroup"
        api.attrs[group, "AXWindow"] = 2
        api.attrs[group, "AXChildren"] = list(range(group * 100, group * 100 + 16))
        for field in cast("list[int]", api.attrs[group, "AXChildren"]):
            api.elements.add(field)
            api.values[field] = f"field{field}"
            api.attrs[field, "AXRole"] = "AXTextField"
            api.attrs[field, "AXWindow"] = 2
    # Keep generated CF object handles disjoint from synthetic AX handles.
    api.next = 10000
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    tree = reader.read()
    assert len(tree.nodes) == len(range(64))
    assert tree.truncated
    reader.close()
    assert not any(api.refs.values())


def test_ipc_budget_is_hard(monkeypatch: pytest.MonkeyPatch) -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    api.calls.clear()
    monkeypatch.setattr("computer_use_agent.window_native._MAX_CALLS", 2)
    with pytest.raises(WindowReadError, match="budget"):
        reader.read()
    ipc = [
        name
        for name, _ in api.calls
        if name.startswith("AX") and name != "AXIsProcessTrusted"
    ]
    assert len(ipc) == _EXPECTED_NODES
    reader.close()


@pytest.mark.parametrize("attribute", ["AXChildren", "AXEnabled", "AXRole"])
def test_allocated_output_on_error_is_released(attribute: str) -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    api.fail_attribute = attribute
    with pytest.raises(WindowReadError, match="timeout"):
        reader.read()
    reader.close()
    assert not any(api.refs.values())


def test_foreign_child_rejected() -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    api.pid_override[3] = 43
    with pytest.raises(WindowReadError, match="target_changed"):
        reader.read()
    reader.close()
    assert not any(api.refs.values())


def test_process_change_during_read_rejects_complete_result() -> None:
    class ChangingAPI(FakeAPI):
        def __init__(self) -> None:
            super().__init__()
            self.incarnations = 0

        def incarnation(self, pid: int) -> tuple[int, int]:
            self.incarnations += 1
            if self.incarnations > _BEFORE_FINAL_VALIDATION:
                self.generation = (101, 2)
            return super().incarnation(pid)

    api = ChangingAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    with pytest.raises(WindowReadError, match="target_changed"):
        reader.read()
    reader.close()
    assert not any(api.refs.values())


def test_short_array_is_not_a_valid_partial_snapshot() -> None:
    class ShrinkingAPI(FakeAPI):
        def call(self, name: str, *args: object) -> int:
            if name == "AXUIElementCopyAttributeValues" and args[0] == _WINDOW:
                self.attrs[2, "AXChildren"] = []
            return super().call(name, *args)

    api = ShrinkingAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    with pytest.raises(WindowReadError, match="unsupported"):
        reader.read()
    reader.close()
    assert not any(api.refs.values())
