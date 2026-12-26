# Copyright 2026 Computer Use Agent contributors
"""Real SDK, PTY and production main with an isolated native catalog."""

from __future__ import annotations

import asyncio
import json
import os
import pty
import re
import runpy
import select
import signal
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from contextlib import AbstractContextManager

    from anyio.abc import Process
    from picker_startup_diagnostics import (
        SdkUnwind,
        StartupDiagnosticError,
        StartupDiagnostics,
    )

_STAND = Path(__file__).parents[1] / "fixtures/window_picker_stand.py"
_HELPERS = runpy.run_path(str(Path(__file__).with_name("test_production_shutdown.py")))
_handles = cast(
    "Callable[[], AbstractContextManager[list[Process]]]", _HELPERS["handles"]
)
_settings = cast("Callable[[int], list[object]]", _HELPERS["settings"])
_DIAGNOSTIC_HELPERS = runpy.run_path(
    str(Path(__file__).parents[1] / "fixtures/picker_startup_diagnostics.py")
)
_Diagnostics = cast(
    "type[StartupDiagnostics]", _DIAGNOSTIC_HELPERS["StartupDiagnostics"]
)
_StartupError = cast(
    "type[StartupDiagnosticError]", _DIAGNOSTIC_HELPERS["StartupDiagnosticError"]
)
_async_prompt = cast(
    "Callable[..., Awaitable[bytes]]", _DIAGNOSTIC_HELPERS["await_prompt"]
)

_TERM_EXIT = 143
_FD_COUNT = 2
_MAX_PROMPT = 32768


def prompt(fd: int, phase: str) -> bytes:
    deadline = time.monotonic() + 5
    raw = bytearray()
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], max(0, deadline - time.monotonic()))
        assert ready
        raw.extend(os.read(fd, 4096))
        assert len(raw) <= _MAX_PROMPT
        assert b"\x1b" not in raw
        if raw.endswith(b"> "):
            if phase in {"APP", "WINDOW"}:
                assert ("Reply " + phase + " N").encode() in raw
                return (phase + " 0\n").encode()
            match = re.search(rb"CONFIRM ([0-9a-f-]{36})", raw)
            assert match is not None
            return match.group(0) + b"\n"
    raise TimeoutError


def check_counter(counter: Path, *, serving: bool) -> None:
    data = json.loads(counter.read_text())
    assert data["mcp_loaded"] is serving
    assert data["refs_closed"] is True
    assert data["fds_closed"] is True
    assert data["tty_closed"] is True
    assert data["writes"] == 0
    assert data["fd_count"] == (_FD_COUNT if serving else 1)


async def check_session(session: ClientSession) -> None:
    tools = await session.list_tools()
    assert [tool.name for tool in tools.tools] == ["observe_window"]
    snapshots = []
    for _ in range(2):
        result = await session.call_tool("observe_window", {})
        assert not result.isError
        data = result.structuredContent
        assert data is not None
        assert "SECRET" not in json.dumps(data)
        assert [node["role"] for node in data["nodes"]] == [
            "window",
            "button",
        ]
        snapshots.append(data["snapshot_id"])
    assert len(set(snapshots)) == len(snapshots)
    denied = await session.call_tool("set_checked", {})
    assert denied.isError


async def sdk_initialize(
    session: ClientSession,
    master: int,
    observer: object,
    diagnostics: StartupDiagnostics,
) -> bool:
    initializing = asyncio.create_task(session.initialize())
    try:
        for phase in ("APP", "WINDOW", "CONFIRM"):
            reply = await _async_prompt(
                master, phase, observer, diagnostics, initializing
            )
            assert not initializing.done()
            os.write(master, reply)
        await initializing
        await check_session(session)
    except _StartupError:
        return False
    except asyncio.CancelledError:
        if diagnostics.failure is None:
            raise
        return False
    finally:
        if not initializing.done():
            initializing.cancel()
        await asyncio.gather(initializing, return_exceptions=True)
    return True


async def sdk_shutdown(child: Process, shutdown: str) -> None:
    status: int | None
    assert child.stdin is not None
    if shutdown == "eof":
        await child.stdin.aclose()
    else:
        os.kill(child.pid, signal.SIGTERM)
    try:
        async with asyncio.timeout(2):
            status = await child.wait()
    except TimeoutError:
        status = child.returncode
        code = "deadline"
    else:
        if status == (0 if shutdown == "eof" else _TERM_EXIT):
            return
        code = "wrong_exit"
    evidence = json.dumps(
        {
            "phase": "shutdown",
            "mode": "eof" if shutdown == "eof" else "term",
            "code": code,
            "exit_code": status,
        }
    )
    raise AssertionError(evidence)


@pytest.mark.parametrize("deadline", [False, True])
def test_picker_shutdown_diagnostic(*, deadline: bool) -> None:
    class Stub:
        returncode = None

        @property
        def stdin(self) -> Stub:
            return self

        async def aclose(self) -> None:
            pass

        async def wait(self) -> int:
            if deadline:
                message = "SECRET"
                raise TimeoutError(message)
            return 1

    with pytest.raises(AssertionError) as failure:
        asyncio.run(sdk_shutdown(cast("Process", Stub()), "eof"))
    assert failure.value.__context__ is None
    assert json.loads(str(failure.value)) == {
        "phase": "shutdown",
        "mode": "eof",
        "code": "deadline" if deadline else "wrong_exit",
        "exit_code": None if deadline else 1,
    }


async def sdk_exchange(
    parameters: StdioServerParameters,
    diagnostics: StartupDiagnostics,
    master: int,
    shutdown: str,
    owned: list[Process],
) -> SdkUnwind:
    unwinding = True
    errors = diagnostics.bind_sdk_stderr()
    try:
        async with (
            asyncio.timeout(20),
            stdio_client(parameters, errlog=errors) as (reader, writer),
        ):
            observer = diagnostics.observe_child(owned[0])
            async with ClientSession(reader, writer) as session:
                unwinding = False
                initialized = await sdk_initialize(
                    session, master, observer, diagnostics
                )
                unwinding = True
            unwinding = False
            if initialized:
                await sdk_shutdown(owned[0], shutdown)
            unwinding = True
    except asyncio.CancelledError:
        if not unwinding and diagnostics.failure is None:
            raise
        return "cancelled"
    except TimeoutError:
        if not unwinding and diagnostics.failure is None:
            raise
        return "timeout"
    except Exception:
        if not unwinding and diagnostics.failure is None:
            raise
        return "error"
    return "completed"


@pytest.mark.parametrize("mode", ["normal", "reorder"])
@pytest.mark.parametrize("shutdown", ["eof", "term"])
def test_picker_retains_window_and_only_exposes_structure(
    tmp_path: Path, mode: str, shutdown: str
) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = _settings(slave)
        counter = tmp_path / "count"
        diagnostics = _Diagnostics("sdk")
        sdk_unwind: SdkUnwind = "completed"
        dummy = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "import time; time.sleep(60)"
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(_STAND), os.ttyname(slave), str(counter), mode, str(dummy.pid)],
        )
        try:
            with _handles() as owned:
                try:
                    sdk_unwind = await sdk_exchange(
                        parameters, diagnostics, master, shutdown, owned
                    )
                finally:
                    diagnostics.revoke_prompt()
                    await diagnostics.close(sdk_unwind)
                diagnostics.raise_if_failed()
                assert not diagnostics.stderr_secret_seen
                assert diagnostics.stderr_eof
                assert diagnostics.stderr_validation == "passed"
            check_counter(counter, serving=True)
            assert json.loads(counter.read_text())["owners_closed"] is True
            assert counter.with_suffix(".closed").exists()
            assert _settings(slave) == original
            assert dummy.returncode is None
        finally:
            diagnostics.revoke_prompt()
            if dummy.returncode is None:
                dummy.terminate()
            await dummy.wait()
            await diagnostics.close(sdk_unwind)
            os.close(master)
            os.close(slave)

    asyncio.run(run())


async def direct_exchange(
    process: asyncio.subprocess.Process,
    master: int,
    mode: str,
    diagnostics: StartupDiagnostics,
    observer: object,
) -> None:
    try:
        for phase in ("APP", "WINDOW", "CONFIRM"):
            reply = await _async_prompt(master, phase, observer, diagnostics)
            if mode == "sigterm" or mode == "sigterm_" + phase.lower():
                process.terminate()
                break
            if mode == phase.lower():
                os.write(master, b"NO\n")
                break
            os.write(master, reply)
    except _StartupError:
        return
    async with asyncio.timeout(2):
        await process.wait()
    assert process.returncode == (_TERM_EXIT if mode.startswith("sigterm") else 1)
    assert process.stdout is not None
    assert process.stderr is not None
    assert await process.stdout.read() == b""


@pytest.mark.parametrize(
    "mode",
    [
        "app",
        "window",
        "confirm",
        "replace",
        "pid_reuse",
        "sigterm",
        "sigterm_window",
        "sigterm_confirm",
        "cleanup_error",
    ],
)
def test_picker_refuses_before_mcp_and_cleans(tmp_path: Path, mode: str) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = _settings(slave)
        counter = tmp_path / "count"
        diagnostics = _Diagnostics("direct")
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(_STAND),
            os.ttyname(slave),
            str(counter),
            mode,
            "42",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        assert process.stderr is not None
        diagnostics.bind_direct_stderr(process.stderr)
        observer = diagnostics.observe_child(process)
        try:
            try:
                await direct_exchange(process, master, mode, diagnostics, observer)
            finally:
                diagnostics.revoke_prompt()
                if process.returncode is None:
                    process.kill()
                    await process.wait()
                await diagnostics.close("not_applicable")
            diagnostics.raise_if_failed()
            assert not diagnostics.stderr_secret_seen
            assert not diagnostics.stderr_traceback_seen
            assert diagnostics.stderr_eof
            assert diagnostics.stderr_validation == "passed"
            check_counter(counter, serving=False)
            if mode == "cleanup_error":
                assert json.loads(counter.read_text())["owners_closed"] is False
                assert not counter.with_suffix(".closed").exists()
            assert _settings(slave) == original
        finally:
            diagnostics.revoke_prompt()
            if process.returncode is None:
                process.kill()
                await process.wait()
            await diagnostics.close("not_applicable")
            os.close(master)
            os.close(slave)

    asyncio.run(run())
