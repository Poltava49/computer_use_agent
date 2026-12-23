# Copyright 2026 Computer Use Agent contributors
"""Instrument real picker ownership without replacing native results."""

import errno
import fcntl
import json
import os
import sys
import termios
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import Protocol, TypeVar
from unittest.mock import patch

import computer_use_agent.window_picker_cli as cli
from computer_use_agent.window_catalog_native import LocalWindowCatalog
from computer_use_agent.window_discovery import API, _Libraries
from computer_use_agent.window_native import NativeWindowReader
from computer_use_agent.window_picker_contracts import Application, PickerEntry


class GuardAPI:
    """Forward real reads, admitting AX creation for only the owned incarnation."""

    def __init__(self, api: API, ownpid: int, publish: Callable[[int], None]) -> None:
        self.api, self.ownpid, self.publish = api, ownpid, publish
        self.expected = api.incarnation(ownpid)
        self.index: int | None = None
        self.create_calls = self.forbidden_calls = 0
        self.own_app_guard = False

    def applications(self) -> tuple[Application, ...]:
        apps = self.api.applications()
        matches = [i for i, app in enumerate(apps) if app.pid == self.ownpid]
        if len(matches) != 1:
            message = "owned_app_missing"
            raise ValueError(message)
        self.index = matches[0]
        self.publish(self.index)
        return apps

    def incarnation(self, pid: int) -> tuple[int, int]:
        return self.api.incarnation(pid)

    def text(self, ref: int) -> str:
        return self.api.text(ref)

    def call(self, name: str, *args: object) -> int:
        if name in {"AXUIElementSetAttributeValue", "AXUIElementPerformAction"}:
            self.forbidden_calls += 1
            message = "forbidden_action"
            raise ValueError(message)
        if name == "AXUIElementCreateApplication":
            if (
                args != (self.ownpid,)
                or type(args[0]) is not int
                or self.api.incarnation(self.ownpid) != self.expected
            ):
                message = "foreign_app"
                raise ValueError(message)
            self.own_app_guard = True
            self.create_calls += 1
        return self.api.call(name, *args)


class Closable(Protocol):
    def close(self) -> None: ...


_T = TypeVar("_T", bound=Closable)


def ensure_session() -> None:
    """Keep SDK-created isolation or establish a private session ourselves."""
    if os.getsid(0) != os.getpid():
        os.setsid()
    if os.getsid(0) != os.getpid():
        message = "private_session_required"
        raise ValueError(message)


def wait_for_release(path: Path) -> None:
    """Keep the controlling session alive for an independent terminal check."""
    deadline = time.monotonic() + 5.0
    while not path.with_suffix(".release").is_file():
        if time.monotonic() >= deadline:
            message = "terminal_observation_timeout"
            raise TimeoutError(message)
        time.sleep(0.01)


class Harness:
    """Retain close failures even if later idempotent cleanup returns."""

    def __init__(self, tty: str, receipt: Path, pid: int) -> None:
        self.tty, self.receipt, self.pid = tty, receipt, pid
        self.stack = ExitStack()
        self.descriptors: list[int] = []
        self.receipts: list[bool] = []
        self.failures: set[int] = set()
        self.tty_closed = False
        self.tty_failed = False
        self.guard: GuardAPI | None = None
        self.duplicate = os.dup
        self.original_terminal = cli._terminal  # noqa: SLF001 -- observe production opening.

    def track(self, value: _T) -> _T:
        close = value.close
        index = len(self.receipts)
        self.receipts.append(False)

        def observed() -> None:
            self.receipts[index] = False
            try:
                close()
            except BaseException:
                self.failures.add(index)
                raise
            else:
                self.receipts[index] = index not in self.failures

        self.stack.enter_context(patch.object(value, "close", observed))
        return value

    def terminal(self) -> cli.WindowTerminal:
        terminal = self.original_terminal()
        self.descriptors.append(terminal._fd)  # noqa: SLF001 -- observe owned descriptor.
        original_exit = terminal.__exit__

        def observed_exit(*args: object) -> None:
            self.tty_closed = False
            try:
                original_exit(*args)
            except BaseException:
                self.tty_failed = True
                raise
            else:
                self.tty_closed = not self.tty_failed

        self.stack.enter_context(patch.object(terminal, "__exit__", observed_exit))
        return terminal

    def catalog(self) -> LocalWindowCatalog:
        owner = self

        def publish(index: int) -> None:
            self.receipt.with_suffix(".app").write_text(json.dumps({"index": index}))

        guard = self.guard = GuardAPI(_Libraries(), self.pid, publish)

        class Catalog(LocalWindowCatalog):
            def select_app(self, index: int) -> tuple[PickerEntry, ...]:
                if (
                    type(index) is not int
                    or index != guard.index
                    or not 0 <= index < len(self._apps)
                    or self._apps[index].pid != owner.pid
                ):
                    message = "foreign_selection"
                    raise ValueError(message)
                return super().select_app(index)

            def take(self, index: int) -> NativeWindowReader:
                return owner.track(super().take(index))

        return self.track(Catalog(consent=True, api=guard))

    def observe_dup(self, fd: int) -> int:
        result = self.duplicate(fd)
        if fd == 0:
            self.descriptors.append(result)
        return result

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
            "own_app_guard": self.guard is not None and self.guard.own_app_guard,
            "create_calls": self.guard.create_calls if self.guard else 0,
            "forbidden_calls": self.guard.forbidden_calls if self.guard else 0,
            "owners_closed": bool(self.receipts) and all(self.receipts),
            "tty_closed": self.tty_closed,
            "fds_closed": closed,
            "fd_count": len(self.descriptors),
            "exit_code": code,
        }
        self.receipt.write_text(json.dumps(data))
        if all(
            data[key] for key in ("owners_closed", "tty_closed", "fds_closed")
        ) and code in {0, 143}:
            self.receipt.with_suffix(".closed").touch()

    def run(self) -> None:
        ensure_session()
        fd = os.open(self.tty, os.O_RDWR | os.O_NOCTTY | os.O_NOFOLLOW)
        try:
            fcntl.ioctl(fd, termios.TIOCSCTTY, 0)
        finally:
            os.close(fd)
        code = 1
        try:
            with self.stack:
                self.stack.enter_context(patch.object(cli, "_catalog", self.catalog))
                self.stack.enter_context(patch.object(cli, "_terminal", self.terminal))
                self.stack.enter_context(patch.object(os, "dup", self.observe_dup))
                self.stack.enter_context(
                    patch.object(sys, "argv", ["picker", "--allow-local-window-picker"])
                )
                try:
                    cli.main()
                    code = 0
                except SystemExit as error:
                    code = error.code if type(error.code) is int else 1
                    raise
        finally:
            self.record(code)
            if code in {0, 143} and self.receipt.with_suffix(".closed").is_file():
                wait_for_release(self.receipt)


if __name__ == "__main__":
    try:
        tty, receipt, pid = sys.argv[1:]
        Harness(tty, Path(receipt), int(pid)).run()
    except Exception:  # noqa: BLE001 -- no raw paths or native/UI errors.
        sys.stderr.write("native_picker_stand_failed\n")
        sys.exit(1)
