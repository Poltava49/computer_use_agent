# Copyright 2026 Computer Use Agent contributors
"""Exercise the live bootstrap and controlling TTY without loading native APIs."""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

from picker_platform import picker_platform
from window_picker_ffi import FakeAPI

from computer_use_agent.window_picker_contracts import Application

_SPEC = importlib.util.spec_from_file_location(
    "native_bootstrap", Path(__file__).with_name("native_window_picker_stand.py")
)
assert _SPEC is not None
assert _SPEC.loader is not None
_STAND = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_STAND)


class OwnedAPI(FakeAPI):
    def __init__(self, pid: int) -> None:
        super().__init__()
        self.pid = pid
        self.other = pid + 1
        self.generations = {pid: (100, 1), self.other: (101, 1)}
        self.pids = dict.fromkeys((1, 2, 3, 4, 5, 8), pid)
        self.attrs[1, "AXWindows"] = [2]
        self.attrs[2, "AXChildren"] = [4]
        self.attrs[4, "AXChildren"] = [3, 5, 8]
        for ref, role in ((4, "AXGroup"), (5, "AXTextField"), (8, "AXCheckBox")):
            self.values[ref] = str(ref)
            self.elements.add(ref)
            self.attrs[ref, "AXRole"] = role
            self.attrs[ref, "AXWindow"] = 2
            self.attrs[ref, "AXEnabled"] = True
        for ref in (3, 5, 8):
            self.attrs[ref, "AXParent"] = 4
        self.attrs[4, "AXParent"] = 2

    def applications(self) -> tuple[Application, ...]:
        return (Application(self.other, "SECRET"), Application(self.pid, "SECRET"))

    def call(self, name: str, *args: object) -> int:
        if name == "AXUIElementCreateApplication":
            assert args == (self.pid,)
            return self.own(1)
        return super().call(name, *args)


if __name__ == "__main__":
    tty, receipt, raw_pid = sys.argv[1:]
    api = OwnedAPI(int(raw_pid))
    try:
        with (
            picker_platform(),
            patch.object(_STAND, "_Libraries", lambda: api),
        ):
            _STAND.Harness(tty, Path(receipt), int(raw_pid)).run()
    finally:
        assert not any(api.refs.values())
