# Copyright 2026 Computer Use Agent contributors
"""Run real production main with only native/TTY seams and close observers."""

import ctypes
import errno
import json
import os
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypeVar
from unittest.mock import patch

from catalog_ffi import FakeAPI

from computer_use_agent import (
    checkbox_picker_cli,
    checkbox_review_cli,
    demo,
    macos_cli,
    macos_native,
    selected_checkbox_cli,
    selected_checkbox_native,
    window_cli,
    window_native,
)
from computer_use_agent.checkbox_catalog_native import CheckboxCatalogNative
from computer_use_agent.selected_checkbox_native import SelectedCheckboxNative
from computer_use_agent.window_native import NativeWindowReader

if TYPE_CHECKING:
    from types import ModuleType


class Closable(Protocol):
    def close(self) -> None: ...


_PID_ARGUMENT = 6

_T = TypeVar("_T", bound=Closable)


def wait_release(root: Path) -> None:
    root.with_suffix(".blocked").touch()
    deadline = time.monotonic() + 8
    while not root.with_suffix(".release").exists():
        if time.monotonic() >= deadline:
            raise TimeoutError
        time.sleep(0.01)


class API(FakeAPI):
    def __init__(self, root: Path, mode: str, pid: int) -> None:
        super().__init__()
        self.root, self.mode, self.pid = root, mode, pid

    def incarnation(self, pid: int) -> tuple[int, int]:
        assert pid == self.pid
        return self.generation

    def call(self, name: str, *args: object) -> int:
        if name == "AXUIElementGetPid":
            self.output(args[1], self.pid, ctypes.c_int)
            return self.error
        result = super().call(name, *args)
        if name == "AXUIElementSetAttributeValue":
            self.root.with_suffix(".writes").write_text(str(self.selected_writes))
            if self.mode == "write_gate":
                wait_release(self.root)
        return result


class Bridge:
    def __init__(self, harness: "Harness") -> None:
        self.harness = harness
        self.checked = False
        self.writes = 0

    def trusted(self) -> bool:
        return True

    def matches(self) -> bool:
        return True

    def read_value(self) -> bool:
        return self.checked

    def settable(self) -> bool:
        return True

    def set_value(self, *, desired: bool) -> None:
        self.writes += 1
        self.checked = desired
        self.harness.root.with_suffix(".writes").write_text(str(self.writes))

    def close(self) -> None:
        return None


class Harness:
    def __init__(self) -> None:
        self.kind, self.tty_path, counter, self.mode, self.app = sys.argv[1:6]
        self.pid = int(sys.argv[6]) if len(sys.argv) > _PID_ARGUMENT else 42
        self.root = Path(counter)
        self.api = API(self.root, self.mode, self.pid)
        self.descriptors: list[int] = []
        self.receipts: list[bool] = []
        self.failed: set[int] = set()
        self.stack = ExitStack()
        self.tty_closed = self.kind not in {
            "checkbox_review_cli",
            "checkbox_picker_cli",
        }
        self.tty_failed = False
        self.original_dup = os.dup

    def track(self, value: _T) -> _T:
        close = value.close
        index = len(self.receipts)
        self.receipts.append(False)

        def observed() -> None:
            self.receipts[index] = False
            try:
                close()
                self.after_close()
            except BaseException:
                self.failed.add(index)
                raise
            else:
                self.receipts[index] = index not in self.failed

        self.stack.enter_context(patch.object(value, "close", observed))
        return value

    def after_close(self) -> None:
        if self.mode == "cleanup_error":
            message = "SECRET cleanup path"
            raise RuntimeError(message)
        if self.mode == "cleanup_gate":
            wait_release(self.root)

    def native(
        self, pid: int, index: int, path: tuple[int, ...], **_kw: object
    ) -> SelectedCheckboxNative:
        if self.mode == "initialize_gate":
            wait_release(self.root)
        return self.track(
            SelectedCheckboxNative(pid, index, path, consent=True, api=self.api)
        )

    def reader(self, pid: int, index: int, **_kw: object) -> NativeWindowReader:
        return self.track(NativeWindowReader(pid, index, consent=True, api=self.api))

    def catalog(self, pid: int, index: int) -> CheckboxCatalogNative:
        return self.track(CheckboxCatalogNative(pid, index, consent=True, api=self.api))

    def terminal(self) -> checkbox_review_cli.Terminal:
        owner = self

        class Terminal(checkbox_review_cli.Terminal):
            def __exit__(self, *args: object) -> None:
                owner.tty_closed = False
                try:
                    super().__exit__(*args)
                except BaseException:
                    owner.tty_failed = True
                    raise
                else:
                    owner.tty_closed = not owner.tty_failed

        fd = os.open(self.tty_path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
        self.descriptors.append(fd)
        return Terminal(fd)

    def observe_dup(self, fd: int) -> int:
        value = self.original_dup(fd)
        if fd == 0:
            self.descriptors.append(value)
        return value

    def bridge(self, _pid: int, _nonce: str) -> Bridge:
        return self.track(Bridge(self))

    def arguments(self) -> list[str]:
        args = ["--pid", str(self.pid), "--window-index", "0"]
        flags = {
            "window_cli": "--allow-selected-window",
            "checkbox_picker_cli": "--allow-checkbox-catalog",
        }
        if self.kind == "demo":
            return ["--demo"]
        if self.kind == "macos_cli":
            return ["--test-app", self.app, "--allow-test-window"]
        if self.kind in flags:
            return [*args, flags[self.kind]]
        flag = (
            "--allow-checkbox-write"
            if self.kind == "selected_checkbox_cli"
            else "--allow-checkbox-preview"
        )
        return [*args, "--checkbox-path", "0/0", flag]

    def seams(self) -> None:
        targets: dict[str, list[tuple[ModuleType, str, object]]] = {
            "checkbox_picker_cli": [
                (checkbox_picker_cli, "_terminal", self.terminal),
                (checkbox_picker_cli, "_catalog", self.catalog),
            ],
            "checkbox_review_cli": [(checkbox_review_cli, "_native", self.native)],
            "selected_checkbox_cli": [
                (selected_checkbox_native, "SelectedCheckboxNative", self.native)
            ],
            "window_cli": [(window_native, "NativeWindowReader", self.reader)],
            "macos_cli": [(macos_native, "NativeBridge", self.bridge)],
            "demo": [],
        }
        self.stack.enter_context(
            patch.object(sys, "argv", [self.kind, *self.arguments()])
        )
        self.stack.enter_context(patch.object(sys, "platform", "darwin"))
        self.stack.enter_context(patch.object(os, "dup", self.observe_dup))
        self.stack.enter_context(
            patch.object(checkbox_review_cli, "_terminal", self.terminal)
        )
        for module, name, replacement in targets[self.kind]:
            self.stack.enter_context(patch.object(module, name, replacement))

    def record(self, code: int) -> None:
        closed = True
        for fd in self.descriptors:
            try:
                os.fstat(fd)
            except OSError as error:
                closed &= error.errno == errno.EBADF
            else:
                closed = False
        data = {
            "refs_closed": all(count == 0 for count in self.api.refs.values()),
            "fds_closed": closed,
            "fd_count": len(self.descriptors),
            "tty_closed": self.tty_closed,
            "owners_closed": all(self.receipts),
            "selected_writes": self.api.selected_writes,
            "sibling_writes": self.api.sibling_writes,
            "exit_code": code,
        }
        self.root.write_text(json.dumps(data))
        keys = ("refs_closed", "fds_closed", "tty_closed", "owners_closed")
        if all(data[key] for key in keys) and code in {0, 130, 143}:
            self.root.with_suffix(".closed").touch()

    def run(self) -> None:
        mains = {
            "demo": demo.main,
            "macos_cli": macos_cli.main,
            "window_cli": window_cli.main,
            "selected_checkbox_cli": selected_checkbox_cli.main,
            "checkbox_review_cli": checkbox_review_cli.main,
            "checkbox_picker_cli": checkbox_picker_cli.main,
        }
        code = 1
        try:
            with self.stack:
                self.seams()
                try:
                    mains[self.kind]()
                    code = 0
                except SystemExit as error:
                    code = error.code if isinstance(error.code, int) else 1
                    raise
        finally:
            self.record(code)


if __name__ == "__main__":
    Harness().run()
