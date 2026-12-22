# Copyright 2026 Computer Use Agent contributors

import asyncio
import os
import pty
import re
import select
import sys
import termios
import time
from pathlib import Path
from uuid import uuid4

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_STAND = Path(__file__).parents[1] / "fixtures" / "checkbox_review_stand.py"
_MAX_PROMPT = 4096


def terminal_configuration(fd: int) -> list[object]:
    settings = termios.tcgetattr(fd)
    if sys.platform == "darwin":
        # Darwin tty.c sets PENDIN internally when ICANON is restored and
        # preserves it across tcsetattr. It is queue state, not a setting.
        # https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/tty.c
        settings[3] &= ~termios.PENDIN
    return settings


def prompt(master: int) -> bytes:
    raw = bytearray()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        ready, _, _ = select.select(
            [master], [], [], max(0, deadline - time.monotonic())
        )
        if not ready:
            break
        raw.extend(os.read(master, 2048))
        assert len(raw) < _MAX_PROMPT
        match = re.search(rb"CONFIRM ([0-9a-f-]{36})", raw)
        if match:
            assert b"SECRET" not in raw
            return match.group(0)
    message = "review_prompt_missing"
    raise AssertionError(message)


def test_sdk_waits_for_local_confirmation_then_writes_once(tmp_path: Path) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original_terminal = terminal_configuration(slave)
        path = tmp_path / "count"
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(_STAND), os.ttyname(slave), str(path), "fake", "1"],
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
                    assert not path.exists()
                    initializing = asyncio.create_task(session.initialize())
                    await asyncio.sleep(0)
                    assert not initializing.done()
                    os.write(master, reply + b"\n")
                    await initializing
                    assert terminal_configuration(slave) == original_terminal
                    tools = await session.list_tools()
                    assert [t.name for t in tools.tools] == ["observe", "set_checked"]

                    async def call(
                        name: str, args: dict[str, object]
                    ) -> dict[str, object]:
                        result = await session.call_tool(name, args)
                        assert not result.isError
                        assert result.structuredContent is not None
                        assert "SECRET" not in result.model_dump_json()
                        return result.structuredContent

                    initial = await call("observe", {})
                    foreign = await call(
                        "set_checked",
                        {
                            "snapshot_id": str(uuid4()),
                            "element_id": str(uuid4()),
                            "desired": True,
                        },
                    )
                    assert foreign["reason"] == "stale"
                    assert not path.exists()
                    initial = await call("observe", {})
                    assert initial["checked"] is False
                    request = {
                        key: initial[key] for key in ("snapshot_id", "element_id")
                    }
                    request["desired"] = True
                    assert (await call("set_checked", request))["reason"] == "confirmed"
                    fresh = await call("observe", {})
                    request.update(
                        {key: fresh[key] for key in ("snapshot_id", "element_id")}
                    )
                    assert (await call("set_checked", request))[
                        "reason"
                    ] == "already_set"
                    assert (await call("observe", {}))["checked"] is True
                    assert path.read_text() == "1"
                errors.seek(0)
                assert "SECRET" not in errors.read()
            assert path.with_suffix(".closed").is_file()
        finally:
            os.close(master)
            os.close(slave)

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["declined", "changed", "extra_line", "extra_tail"])
def test_no_mcp_or_writes_after_failed_confirmation(tmp_path: Path, mode: str) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original_terminal = terminal_configuration(slave)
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
                    "1",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                reply = await asyncio.to_thread(prompt, master)
                if mode == "changed":
                    path.with_suffix(".changed").touch()
                elif mode == "declined":
                    reply = b"NO"
                payload = reply + b"\n"
                if mode == "extra_line":
                    payload += b"EXTRA\n"
                elif mode == "extra_tail":
                    payload += b"EXTRA"
                os.write(master, payload)
                out, errors = await process.communicate()
                assert process.returncode == 1
                assert out == b""
                assert errors == b"review_stand_failed\n"
                assert not path.exists()
                assert not path.with_suffix(".served").exists()
                assert path.with_suffix(".closed").is_file()
                assert terminal_configuration(slave) == original_terminal
        finally:
            if process is not None and process.returncode is None:
                process.kill()
                await process.wait()
            os.close(master)
            os.close(slave)

    asyncio.run(run())
