# Copyright 2026 Computer Use Agent contributors

"""Controlled child gates distinguish exit evidence from a prompt deadline."""

from __future__ import annotations

import asyncio
import os
import pty
import runpy
import sys
import traceback
from contextlib import ExitStack, asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any, Self, cast

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

    from picker_startup_diagnostics import ExitObserver, StartupDiagnostics

import pytest

_HELPER = Path(__file__).parents[1] / "fixtures" / "picker_startup_diagnostics.py"
_STAND = Path(__file__).parents[1] / "fixtures" / "picker_startup_stand.py"
_EARLY_EXIT = 7


@pytest.mark.parametrize("mode", ["early_exit", "hold_no_prompt"])
def test_gated_child_has_closed_snapshot_before_cleanup(
    mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    helpers: dict[str, Any] = runpy.run_path(str(_HELPER))
    clock = [0.0]
    monkeypatch.setitem(helpers["await_prompt"].__globals__, "_now", lambda: clock[0])

    async def run() -> None:
        async with asyncio.timeout(10):
            with ExitStack() as stack:
                endpoints = [*pty.openpty(), *os.pipe(), *os.pipe()]
                files = [
                    stack.enter_context(os.fdopen(fd, "r+b", buffering=0))
                    for fd in endpoints
                ]
                (
                    master,
                    _slave,
                    control_read,
                    control_write,
                    status_read,
                    status_write,
                ) = files
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-I",
                    "-S",
                    str(_STAND),
                    mode,
                    str(control_read.fileno()),
                    str(status_write.fileno()),
                    pass_fds=(control_read.fileno(), status_write.fileno()),
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                control_read.close()
                status_write.close()
                diagnostics = helpers["StartupDiagnostics"]("direct")
                assert process.stderr is not None
                diagnostics.bind_direct_stderr(process.stderr)
                observer = diagnostics.observe_child(process)
                ready = asyncio.StreamReader()
                loop = asyncio.get_running_loop()
                transport, _ = await loop.connect_read_pipe(
                    lambda: asyncio.StreamReaderProtocol(ready), status_read
                )
                try:
                    assert await ready.readexactly(1) == b"R"
                    await check_gated_prompt(
                        helpers,
                        diagnostics,
                        observer,
                        master.fileno(),
                        mode,
                        control=control_write.fileno(),
                        clock=clock,
                        monkeypatch=monkeypatch,
                    )
                    expected = _EARLY_EXIT if mode == "early_exit" else 0
                    assert await process.wait() == expected
                    assert diagnostics.failure is not None
                    saved = diagnostics.failure.to_dict()
                    cleanup = await diagnostics.close("not_applicable")
                    assert cleanup.code == "completed"
                    assert diagnostics.failure.to_dict() == saved
                    assert diagnostics.stderr_eof
                    assert diagnostics.stderr_validation == "passed"
                    assert process.stdout is not None
                    assert await process.stdout.read() == b""
                finally:
                    diagnostics.revoke_prompt()
                    if process.returncode is None:
                        process.kill()
                        await process.wait()
                    await diagnostics.close("not_applicable")
                    transport.close()

    asyncio.run(run())


async def check_gated_prompt(
    helpers: dict[str, Any],
    diagnostics: StartupDiagnostics,
    observer: ExitObserver,
    master: int,
    mode: str,
    *,
    control: int,
    clock: list[float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loop = asyncio.get_running_loop()
    armed = asyncio.Event()
    original = loop.add_reader

    def registered(fd: int, callback: Callable[..., object], *args: object) -> None:
        original(fd, callback, *args)
        if fd == master:
            armed.set()

    monkeypatch.setattr(loop, "add_reader", registered)
    task = asyncio.create_task(
        helpers["await_prompt"](master, "APP", observer, diagnostics)
    )
    await armed.wait()
    if mode == "early_exit":
        os.write(control, b"G")
    else:
        clock[0] = 5.0
        diagnostics.wake()
    with pytest.raises(helpers["StartupDiagnosticError"]):
        await task
    assert diagnostics.failure is not None
    saved = diagnostics.failure.to_dict()
    assert saved["phase"] == "APP"
    assert saved["pty_bytes"] == 0
    if mode == "early_exit":
        assert saved["code"] == "child_exit"
        assert saved["exit_state"] == "exit_observed"
        assert saved["exit_code"] == _EARLY_EXIT
    else:
        assert saved["code"] == "deadline"
        assert saved["exit_state"] == "exit_not_observed"
        assert saved["exit_code"] is None
        os.write(control, b"G")


def test_sdk_cancelled_primary_and_unwind_error_remain_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wiring = runpy.run_path(
        str(Path(__file__).with_name("test_window_picker_stdio.py"))
    )
    namespace = wiring["sdk_exchange"].__globals__

    async def run() -> None:
        async with asyncio.timeout(10):
            child = FakeChild()
            diagnostics = namespace["_Diagnostics"]("sdk")
            marker = "PRIVATE_SDK_UNWIND"

            real_prompt = cast(
                "Callable[..., Awaitable[bytes]]", namespace["_async_prompt"]
            )

            @asynccontextmanager
            async def transport(
                *args: object, **kwargs: object
            ) -> AsyncIterator[tuple[None, None]]:
                try:
                    yield None, None
                finally:
                    child.returncode = 0
                    child.exited.set()
                raise RuntimeError(marker)

            async def cancelled_prompt(*args: object) -> bytes:
                await FakeSession.started.wait()
                master, slave = pty.openpty()
                task = asyncio.current_task()
                assert task is not None
                asyncio.get_running_loop().call_soon(task.cancel)
                try:
                    return await real_prompt(
                        master, "APP", args[2], diagnostics, args[4]
                    )
                finally:
                    diagnostics.revoke_prompt()
                    os.close(master)
                    os.close(slave)

            monkeypatch.setitem(namespace, "stdio_client", transport)
            monkeypatch.setitem(namespace, "ClientSession", FakeSession)
            monkeypatch.setitem(namespace, "_async_prompt", cancelled_prompt)
            unwind = await wiring["sdk_exchange"](
                object(), diagnostics, -1, "eof", [child]
            )
            assert unwind == "error"
            cleanup = await diagnostics.close(unwind)
            assert cleanup.sdk_unwind == "error"
            assert cleanup.code == "error"
            with pytest.raises(namespace["_StartupError"]) as caught:
                diagnostics.raise_if_failed()
            assert caught.value.failure.code == "cancelled"
            assert caught.value.cleanup.sdk_unwind == "error"
            assert marker not in "".join(traceback.format_exception(caught.value))
            assert caught.value.__context__ is None
            assert FakeSession.initialize_cancelled

    asyncio.run(run())


class FakeChild:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.exited = asyncio.Event()

    async def wait(self) -> int:
        await self.exited.wait()
        assert self.returncode is not None
        return self.returncode


class FakeSession:
    initialize_cancelled = False
    started: asyncio.Event

    def __init__(self, *args: object) -> None:
        type(self).initialize_cancelled = False
        type(self).started = asyncio.Event()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def initialize(self) -> None:
        try:
            type(self).started.set()
            await asyncio.Event().wait()
        finally:
            type(self).initialize_cancelled = True
