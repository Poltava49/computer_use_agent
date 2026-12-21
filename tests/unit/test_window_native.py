# Copyright 2026 Computer Use Agent contributors

import ctypes
from typing import cast

import pytest

from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_native import NativeWindowReader, _Libraries, _ProcBSDInfo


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

    def own(self, ref: int) -> int:
        self.refs[ref] = self.refs.get(ref, 0) + 1
        return ref

    def allocate(self, value: object) -> int:
        self.next += 1
        self.values[self.next] = value
        return self.own(self.next)

    def incarnation(self, pid: int) -> tuple[int, int]:
        assert pid == 42
        return self.generation

    def output(self, pointer: object, value: int, kind: type = ctypes.c_void_p) -> None:
        ctypes.cast(pointer, ctypes.POINTER(kind)).contents.value = value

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
        types = {"CFArrayGetTypeID": 10, "CFStringGetTypeID": 11,
                 "CFBooleanGetTypeID": 12, "AXUIElementGetTypeID": 13}
        if name in types:
            return types[name]
        if name == "CFGetTypeID":
            value = self.values[ref]
            return 13 if ref in self.elements else 10 if isinstance(value, list) else 12 if type(value) is bool else 11 if isinstance(value, str) else 14
        if name == "CFBooleanGetValue":
            return int(cast("bool", self.values[ref]))
        if name == "CFArrayGetCount":
            return len(cast("list[int]", self.values[ref]))
        if name == "CFArrayGetValueAtIndex":
            return cast("list[int]", self.values[ref])[cast("int", args[1])]
        if name == "AXUIElementSetMessagingTimeout":
            assert args[1] == 0.1
            return self.error
        if name == "AXUIElementGetPid":
            self.output(args[1], 42, ctypes.c_int)
            return self.error
        attribute = cast("str", self.values[cast("int", args[1])])
        assert attribute in {"AXWindows", "AXChildren", "AXRole", "AXEnabled", "AXWindow"}
        if (ref, attribute) not in self.attrs:
            return -25205
        value = self.attrs[ref, attribute]
        if name == "AXUIElementGetAttributeValueCount":
            self.output(args[2], len(cast("list[int]", value)), ctypes.c_long)
        elif name == "AXUIElementCopyAttributeValues":
            assert args[2] == 0
            self.output(args[4], self.allocate(cast("list[int]", value)[:cast("int", args[3])]))
        elif name == "AXUIElementCopyAttributeValue":
            assert attribute not in {"AXChildren", "AXWindows"}
            self.output(args[2], self.own(cast("int", value)) if attribute == "AXWindow" else self.allocate(value))
        else:
            raise AssertionError(name)
        return self.error


def test_read_only_tree_and_cleanup() -> None:
    api = FakeAPI()
    reader = NativeWindowReader(42, 0, consent=True, api=api)
    tree = reader.read()
    assert [(n.role, n.parent, n.index, n.enabled) for n in tree.nodes] == [
        ("window", None, 0, True), ("button", 0, 0, True)
    ]
    assert not tree.truncated
    assert not hasattr(reader, "set_value")
    assert not hasattr(reader, "perform_action")
    reader.close()
    reader.close()
    assert not any(api.refs.values())
    with pytest.raises(WindowReadError, match="closed"):
        reader.read()


@pytest.mark.parametrize("pid,index,consent", [(True, 0, True), (0, 0, True), (42, True, True), (42, 64, True), (42, -1, True), (42, 0, False)])
def test_invalid_local_selection_has_no_io(pid: int, index: int, *, consent: bool) -> None:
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
    assert len(reader.read().nodes) == 2
    reader.close()


@pytest.mark.parametrize("role,expected", [("AXTextField", "text_field"), ("AXSecureTextField", "text_field"), ("AXCheckBox", "checkbox"), ("AXGroup", "group"), ("AXUnknown", "other")])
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
    assert len(tree.nodes) == 2
    assert tree.truncated
    assert all(cast("int", args[3]) <= 16 for name, args in api.calls if name == "AXUIElementCopyAttributeValues" and api.values[cast("int", args[1])] == "AXChildren")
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
    assert ctypes.sizeof(_ProcBSDInfo) == 136
    assert _ProcBSDInfo.pbi_start_tvsec.offset == 120
    assert _ProcBSDInfo.pbi_start_tvusec.offset == 128
    assert not hasattr(_Libraries, "set_value")
