# Copyright 2026 Computer Use Agent contributors

import asyncio
import json
import os
import pty
import re
import runpy
import select
import sys
import termios
import time
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

_TESTS = Path(__file__).parents[1]
_STAND = _TESTS / "fixtures" / "picker_stand.py"
_MAX_PROMPT = 4096


def settings(fd: int) -> list[object]:
    value = termios.tcgetattr(fd)
    if sys.platform == "darwin":
        value[3] &= ~termios.PENDIN  # Kernel queue state; all settings remain checked.
    return value


def prompt(master: int, *, confirmation: bool = False) -> bytes:
    deadline = time.monotonic() + 5
    raw = bytearray()
    while time.monotonic() < deadline:
        ready, _, _ = select.select(
            [master], [], [], max(0, deadline - time.monotonic())
        )
        assert ready
        raw.extend(os.read(master, 2048))
        assert len(raw) < _MAX_PROMPT
        assert b"SECRET" not in raw
        if not confirmation and b"Reply PICK N" in raw:
            assert b'"index": 0' in raw
            assert b'"index": 1' in raw
            return b"PICK 0"
        match = re.search(rb"CONFIRM ([0-9a-f-]{36})", raw)
        if confirmation and match:
            return match.group(0)
    raise TimeoutError


def wait_file(path: Path) -> None:
    deadline = time.monotonic() + 3
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert path.exists()


@pytest.mark.parametrize("mutation", ["normal", "reorder"])
def test_real_picker_sdk_pipeline(tmp_path: Path, mutation: str) -> None:
    check = cast(
        "Callable[[ClientSession], Awaitable[None]]",
        runpy.run_path(str(_TESTS / "manual" / "selected_checkbox_smoke.py"))["check"],
    )

    async def run() -> None:
        master, slave = pty.openpty()
        original = settings(slave)
        path = tmp_path / "count"
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                str(_STAND),
                os.ttyname(slave),
                str(path),
                "fake",
                "42",
                mutation,
            ],
        )
        try:
            with path.with_suffix(".stderr").open("w+") as errors:
                async with (
                    asyncio.timeout(15),
                    stdio_client(parameters, errlog=errors) as (reader, writer),
                    ClientSession(reader, writer) as session,
                ):
                    reply = await asyncio.to_thread(prompt, master)
                    assert not path.with_suffix(".served").exists()
                    os.write(master, reply + b"\n")
                    reply = await asyncio.to_thread(prompt, master, confirmation=True)
                    assert not path.with_suffix(".served").exists()
                    os.write(master, reply + b"\n")
                    await check(session)
                    assert settings(slave) == original
                errors.seek(0)
                assert "SECRET" not in errors.read()
            assert json.loads(path.read_text()) == {
                "selected_writes": 1,
                "sibling_writes": 0,
            }
            assert path.with_suffix(".closed").is_file()
        finally:
            os.close(master)
            os.close(slave)

    asyncio.run(run())


@pytest.mark.parametrize(
    "mutation", ["invalid", "extra_line", "extra_tail", "confirm", "replace", "queued"]
)
def test_picker_rejects_without_serving_or_writing(
    tmp_path: Path, mutation: str
) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = settings(slave)
        path = tmp_path / "count"
        process: asyncio.subprocess.Process | None = None
        try:
            async with asyncio.timeout(15):
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    str(_STAND),
                    os.ttyname(slave),
                    str(path),
                    "fake",
                    "42",
                    mutation,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                reply = await asyncio.to_thread(prompt, master)
                payload = b"PICK 00\n" if mutation == "invalid" else reply + b"\n"
                if mutation == "extra_line":
                    payload += b"EXTRA\n"
                elif mutation == "extra_tail":
                    payload += b"EXTRA"
                os.write(master, payload)
                if mutation == "confirm":
                    await asyncio.to_thread(prompt, master, confirmation=True)
                    os.write(master, b"NO\n")
                elif mutation == "queued":
                    await asyncio.to_thread(wait_file, path.with_suffix(".taking"))
                    os.write(master, b"EXTRA")
                    path.with_suffix(".release").touch()
                out, errors = await process.communicate()
                assert process.returncode == 1
                assert out == b""
                assert errors == b"picker_stand_failed\n"
                assert not path.with_suffix(".served").exists()
                assert path.with_suffix(".closed").is_file()
                assert json.loads(path.read_text()) == {
                    "selected_writes": 0,
                    "sibling_writes": 0,
                }
                assert settings(slave) == original
        finally:
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
            os.close(master)
            os.close(slave)

    asyncio.run(run())
