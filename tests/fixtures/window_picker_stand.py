# Copyright 2026 Computer Use Agent contributors
"""Real window picker main with isolated native/TTY seams and close observations."""

import errno
import json
import os
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from typing import Protocol, TypeVar
from unittest.mock import patch

from window_picker_ffi import FakeAPI

import computer_use_agent.window_picker_cli as cli
from computer_use_agent.lifecycle import stop_event
from computer_use_agent.window_catalog_native import LocalWindowCatalog
from computer_use_agent.window_contracts import NativeTree
from computer_use_agent.window_native import NativeWindowReader
from computer_use_agent.window_picker_contracts import Application, PickerEntry


class Closable(Protocol):
    def close(self) -> None: ...


_FIRST_PID = 42
_SECOND_PID = 43
_FALLBACK_PID = 44

_T = TypeVar("_T", bound=Closable)


class Harness:
    def __init__(self) -> None:
        tty, root, self.mode, pid = sys.argv[1:]
        self.tty, self.root, self.pid = tty, Path(root), int(pid)
        self.api = FakeAPI()
        self.other_pid = _SECOND_PID if self.pid != _SECOND_PID else _FALLBACK_PID
        self.api.generations = {
            self.pid: self.api.generations[_FIRST_PID],
            self.other_pid: self.api.generations[_SECOND_PID],
        }
        self.api.pids = {
            ref: self.pid if value == _FIRST_PID else self.other_pid
            for ref, value in self.api.pids.items()
        }
        self.api.attrs[7, "AXRole"] = "AXCheckBox"
        self.descriptors: list[int] = []
        self.receipts: list[bool] = []
        self.failures: set[int] = set()
        self.stack = ExitStack()
        self.tty_closed = False
        self.duplicate = os.dup
        self.original_call = self.api.call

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
                self.failures.add(index)
                raise
            else:
                self.receipts[index] = index not in self.failures

        self.stack.enter_context(patch.object(value, "close", observed))
        return value

    def after_close(self) -> None:
        if self.mode == "cleanup_error":
            message = "SECRET release"
            raise OSError(message)

    def terminal(self) -> cli.WindowTerminal:
        owner = self

        class Terminal(cli.WindowTerminal):
            def __exit__(self, *args: object) -> None:
                super().__exit__(*args)
                owner.tty_closed = True

        fd = os.open(self.tty, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
        self.descriptors.append(fd)
        return Terminal(fd)

    def gate_reader(self, reader: NativeWindowReader) -> None:
        event = stop_event()
        assert event is not None
        original = reader.read

        def read() -> NativeTree:
            self.root.with_suffix(".reading").touch()
            if not event.wait(5):
                raise TimeoutError
            self.root.with_suffix(".stopping").touch()
            deadline = time.monotonic() + 5
            while not self.root.with_suffix(".release").exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError
                time.sleep(0.01)
            if self.mode == "readonly_read_gate_error":
                message = "SECRET late native failure"
                raise RuntimeError(message)
            return original()

        self.stack.enter_context(patch.object(reader, "read", read))

    def catalog(self) -> LocalWindowCatalog:
        owner = self

        class Catalog(LocalWindowCatalog):
            def select_app(self, index: int) -> tuple[PickerEntry, ...]:
                entries = super().select_app(index)
                if owner.mode == "reorder":
                    owner.api.attrs[1, "AXWindows"] = [6, 2]
                elif owner.mode == "replace":
                    owner.api.attrs[1, "AXWindows"] = [6]
                elif owner.mode == "pid_reuse":
                    owner.api.generations[owner.pid] = (999, 1)
                return entries

            def take(self, index: int) -> NativeWindowReader:
                reader = super().take(index)
                if owner.mode in {
                    "readonly_read_gate_success",
                    "readonly_read_gate_error",
                }:
                    owner.gate_reader(reader)
                return owner.track(reader)

        return self.track(Catalog(consent=True, api=self.api))

    def applications(self) -> tuple[Application, ...]:
        return (
            Application(self.pid, "SECRET app\x1b[2J"),
            Application(self.other_pid, "Other app"),
        )

    def call(self, name: str, *args: object) -> int:
        if name == "AXUIElementCreateApplication":
            return self.api.own(1 if args[0] == self.pid else 10)
        return self.original_call(name, *args)

    def observe_dup(self, fd: int) -> int:
        duplicate = self.duplicate(fd)
        if fd == 0:
            self.descriptors.append(duplicate)
        return duplicate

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
            "mcp_loaded": "mcp" in sys.modules,
            "refs_closed": not any(self.api.refs.values()),
            "fds_closed": closed,
            "fd_count": len(self.descriptors),
            "owners_closed": all(self.receipts),
            "tty_closed": self.tty_closed,
            "writes": sum(
                name in {"AXUIElementSetAttributeValue", "AXUIElementPerformAction"}
                for name, _ in self.api.calls
            ),
            "exit_code": code,
        }
        self.root.write_text(json.dumps(data))
        keys = ("refs_closed", "fds_closed", "owners_closed", "tty_closed")
        if all(data[key] for key in keys) and code in {0, 143}:
            self.root.with_suffix(".closed").touch()

    def run(self) -> None:
        code = 1
        try:
            with self.stack:
                self.stack.enter_context(patch.object(cli, "_catalog", self.catalog))
                self.stack.enter_context(patch.object(cli, "_terminal", self.terminal))
                self.stack.enter_context(patch.object(sys, "platform", "darwin"))
                self.stack.enter_context(
                    patch.object(sys, "argv", ["picker", "--allow-local-window-picker"])
                )
                self.stack.enter_context(
                    patch.object(self.api, "applications", self.applications)
                )
                self.stack.enter_context(patch.object(self.api, "call", self.call))
                self.stack.enter_context(patch.object(os, "dup", self.observe_dup))
                try:
                    cli.main()
                    code = 0
                except SystemExit as error:
                    code = error.code if type(error.code) is int else 1
                    raise
        finally:
            self.record(code)


if __name__ == "__main__":
    Harness().run()
