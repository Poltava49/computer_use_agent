# Copyright 2026 Computer Use Agent contributors
"""Synthetic AX boundary; never loads native frameworks."""

import ctypes
from typing import cast

_PID = 42
_TIMEOUT = 0.1
_SELECTED = 3
_SIBLING = 5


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


class _CheckboxAPI(ReadAPI):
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


class FakeAPI(_CheckboxAPI):
    """Two independent checkboxes under one retained window/group."""

    def __init__(self) -> None:
        super().__init__()
        self.elements.add(5)
        self.values[5] = "sibling"
        self.attrs[4, "AXRole"] = "AXGroup"
        self.attrs[4, "AXEnabled"] = True
        self.attrs[4, "AXChildren"] = [3, 5]
        for attribute in ("AXRole", "AXParent", "AXWindow", "AXEnabled", "AXValue"):
            self.attrs[5, attribute] = self.attrs[3, attribute]
        self.selected_writes = 0
        self.sibling_writes = 0
        self.value_reads = 0

    @property
    def checked(self) -> bool:
        """Return independently inspected selected state."""
        return self.attrs[3, "AXValue"] is True

    @property
    def sibling_checked(self) -> bool:
        """Return independently inspected sibling state."""
        return self.attrs[5, "AXValue"] is True

    def reorder(self) -> None:
        """Move the selected object without replacing it."""
        self.attrs[4, "AXChildren"] = [5, 3]

    def replace(self) -> None:
        """Replace the selected object by a visually identical new one."""
        self.elements.add(6)
        self.values[6] = "replacement"
        for attribute in ("AXRole", "AXParent", "AXWindow", "AXEnabled", "AXValue"):
            self.attrs[6, attribute] = self.attrs[3, attribute]
        self.attrs[4, "AXChildren"] = [6, 5]

    def call(self, name: str, *args: object) -> int:
        """Count exactly the selected and sibling setter entries."""
        if (
            name == "AXUIElementCopyAttributeValue"
            and self.values.get(cast("int", args[1])) == "AXValue"
        ):
            self.value_reads += 1
        if name == "AXUIElementSetAttributeValue":
            if args[0] == _SELECTED:
                self.selected_writes += 1
            elif args[0] == _SIBLING:
                self.sibling_writes += 1
        return super().call(name, *args)
