# Copyright 2026 Computer Use Agent contributors
"""Real SDK, PTY and production main with an isolated native catalog."""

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
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from anyio.abc import Process

_STAND = Path(__file__).parents[1] / "fixtures/window_picker_stand.py"
_HELPERS = runpy.run_path(str(Path(__file__).with_name("test_production_shutdown.py")))
_handles = cast(
    "Callable[[], AbstractContextManager[list[Process]]]", _HELPERS["handles"]
)
_settings = cast("Callable[[int], list[object]]", _HELPERS["settings"])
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


@pytest.mark.parametrize("mode", ["normal", "reorder"])
@pytest.mark.parametrize("shutdown", ["eof", "term"])
def test_picker_retains_window_and_only_exposes_structure(
    tmp_path: Path, mode: str, shutdown: str
) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = _settings(slave)
        counter = tmp_path / "count"
        dummy = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "import time; time.sleep(60)"
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(_STAND), os.ttyname(slave), str(counter), mode, str(dummy.pid)],
        )
        try:
            with (tmp_path / "stderr").open("w+") as errors, _handles() as owned:
                async with (
                    asyncio.timeout(20),
                    stdio_client(parameters, errlog=errors) as (reader, writer),
                ):
                    async with ClientSession(reader, writer) as session:
                        initializing = asyncio.create_task(session.initialize())
                        for phase in ("APP", "WINDOW", "CONFIRM"):
                            reply = await asyncio.to_thread(prompt, master, phase)
                            assert not initializing.done()
                            os.write(master, reply)
                        await initializing
                        await check_session(session)
                    child = owned[0]
                    assert child.stdin is not None
                    if shutdown == "eof":
                        await child.stdin.aclose()
                    else:
                        os.kill(child.pid, signal.SIGTERM)
                    async with asyncio.timeout(2):
                        assert await child.wait() == (
                            0 if shutdown == "eof" else _TERM_EXIT
                        )
                errors.seek(0)
                assert "SECRET" not in errors.read()
            check_counter(counter, serving=True)
            assert json.loads(counter.read_text())["owners_closed"] is True
            assert counter.with_suffix(".closed").exists()
            assert _settings(slave) == original
            assert dummy.returncode is None
        finally:
            if dummy.returncode is None:
                dummy.terminate()
            await dummy.wait()
            os.close(master)
            os.close(slave)

    asyncio.run(run())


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
        try:
            for phase in ("APP", "WINDOW", "CONFIRM"):
                reply = await asyncio.to_thread(prompt, master, phase)
                if mode == "sigterm" or mode == "sigterm_" + phase.lower():
                    process.terminate()
                    break
                if mode == phase.lower():
                    os.write(master, b"NO\n")
                    break
                os.write(master, reply)
            async with asyncio.timeout(2):
                await process.wait()
            assert process.returncode == (
                _TERM_EXIT if mode.startswith("sigterm") else 1
            )
            assert process.stdout is not None
            assert process.stderr is not None
            assert await process.stdout.read() == b""
            output = await process.stderr.read()
            assert b"SECRET" not in output
            assert b"Traceback" not in output
            check_counter(counter, serving=False)
            if mode == "cleanup_error":
                assert json.loads(counter.read_text())["owners_closed"] is False
                assert not counter.with_suffix(".closed").exists()
            assert _settings(slave) == original
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            os.close(master)
            os.close(slave)

    asyncio.run(run())
