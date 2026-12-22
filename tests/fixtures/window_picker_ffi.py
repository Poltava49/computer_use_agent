# Copyright 2026 Computer Use Agent contributors
"""Two applications/windows with independent native identity and display text."""

import ctypes
from typing import cast

from catalog_ffi import ReadAPI

from computer_use_agent.window_picker_contracts import Application

_FIRST_PID = 42


class FakeAPI(ReadAPI):
    def __init__(self) -> None:
        super().__init__()
        self.pids = {1: 42, 2: 42, 3: 42, 6: 42, 7: 42, 10: 43, 11: 43}
        self.values.update(
            {
                6: "other-window",
                7: "other-button",
                10: "other-app",
                11: "foreign-window",
            }
        )
        self.elements.update({6, 7, 10, 11})
        self.attrs[1, "AXWindows"] = [2, 6]
        self.attrs.update(
            {
                (2, "AXTitle"): "First SECRET\x1b window",
                (6, "AXTitle"): "Second window",
                (6, "AXRole"): "AXWindow",
                (6, "AXChildren"): [7],
                (6, "AXEnabled"): True,
                (7, "AXRole"): "AXButton",
                (7, "AXWindow"): 6,
                (7, "AXEnabled"): True,
                (10, "AXWindows"): [11],
                (11, "AXRole"): "AXWindow",
                (11, "AXTitle"): "Other app window",
            }
        )
        self.generations = {42: (100, 1), 43: (101, 1)}

    def applications(self) -> tuple[Application, ...]:
        return (Application(42, "Example app"), Application(43, "Other app"))

    def incarnation(self, pid: int) -> tuple[int, int]:
        return self.generations[pid]

    def text(self, ref: int) -> str:
        value = self.values[ref]
        assert type(value) is str
        return value

    def call(self, name: str, *args: object) -> int:
        if name == "AXUIElementCreateApplication":
            return self.own(1 if args[0] == _FIRST_PID else 10)
        if name == "AXUIElementGetPid":
            self.output(args[1], self.pids[cast("int", args[0])], ctypes.c_int)
            return self.error
        if (
            name == "AXUIElementCopyAttributeValue"
            and self.values.get(cast("int", args[1])) == "AXTitle"
        ):
            value = self.attrs.get((cast("int", args[0]), "AXTitle"))
            if value is None:
                return -25205
            self.output(args[2], self.allocate(value))
            return self.error
        return super().call(name, *args)
