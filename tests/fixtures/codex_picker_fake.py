# Copyright 2026 Computer Use Agent contributors
"""Offline Codex process double using the actual MCP picker transport."""

import asyncio
import json
import os
import signal
import sys
import tomllib
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO, cast
from unittest.mock import patch

import mcp.client.stdio as sdk_stdio
from anyio.abc import Process
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_Factory = Callable[
    [str, list[str], dict[str, str] | None, TextIO, Path | str | None],
    Awaitable[Process],
]


def emit(event: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()


def configuration() -> tuple[str, list[str]]:
    argv = sys.argv[1:]
    settings = tomllib.loads(
        "\n".join(argv[i + 1] for i, value in enumerate(argv) if value == "-c")
    )
    assert "--strict-config" in argv
    assert "--ignore-user-config" in argv
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert settings["forced_login_method"] == "chatgpt"
    cua = settings["mcp_servers"]["cua"]
    assert cua["enabled_tools"] == ["observe", "set_checked"]
    args = list(cua["args"])
    assert Path(args[0]).name == "picker_stand.py"
    assert args[3] == "real"
    return str(cua["command"]), args


async def steps(session: ClientSession, root: Path, mode: str) -> bool:
    refs: dict[str, object] = {}
    for index in range(5):
        name = "observe" if index % 2 == 0 else "set_checked"
        arguments = {} if name == "observe" else refs
        result = await session.call_tool(name, arguments)
        assert not result.isError
        assert result.structuredContent is not None
        value = result.structuredContent
        emit(
            {
                "type": "item.completed",
                "item": {
                    "id": str(index),
                    "type": "mcp_tool_call",
                    "server": "cua",
                    "tool": name,
                    "arguments": arguments,
                    "status": "completed",
                    "result": {"structured_content": value},
                },
            }
        )
        if index == 0 and mode == "partial_quota":
            emit(
                {
                    "type": "turn.failed",
                    "error": {"message": "usage limit SECRET"},
                }
            )
            return False
        if index == 0 and mode == "partial":
            (root / "fake.active").touch()
            await asyncio.Event().wait()
        if name == "observe":
            refs = {key: value[key] for key in ("snapshot_id", "element_id")}
            refs["desired"] = True
    return True


@contextmanager
def process_handles() -> Iterator[list[Process]]:
    original = cast(
        "_Factory",
        sdk_stdio._create_platform_compatible_process,  # noqa: SLF001 -- observe the SDK-owned test child.
    )
    owned: list[Process] = []

    async def create(
        command: str,
        args: list[str],
        env: dict[str, str] | None = None,
        errlog: TextIO = sys.stderr,
        cwd: Path | str | None = None,
    ) -> Process:
        process = await original(command, args, env, errlog, cwd)
        owned.append(process)
        return process

    with patch.object(sdk_stdio, "_create_platform_compatible_process", create):
        yield owned


async def signal_mcp(root: Path, process: Process, *, force: bool) -> None:
    assert not (root / "picker.closed").exists()
    pid = int((root / "mcp.pid").read_text())
    assert process.pid == pid
    assert os.getpgid(pid) == pid
    os.killpg(pid, signal.SIGKILL if force else signal.SIGTERM)
    async with asyncio.timeout(2):
        code = await process.wait()
    assert code == (-signal.SIGKILL if force else 0)


async def run() -> None:
    command, args = configuration()
    marker = Path(args[2])
    root = marker.parent
    with (root / "fake-executions").open("a") as stream:
        stream.write("exec\n")
    mode_path = root / "fake-mode"
    mode = mode_path.read_text() if mode_path.exists() else "normal"
    if mode in {"quota", "auth"}:
        message = "usage limit SECRET" if mode == "quota" else "token expired SECRET"
        emit({"type": "turn.failed", "error": {"message": message}})
        return
    if mode == "waiting":
        (root / "fake.active").touch()
        await asyncio.Event().wait()
    # Offline-only FFI replacement. Production builder has no arbitrary seam.
    args[0] = str(Path(__file__).with_name("codex_picker_stand_fake.py"))
    args[3:5] = ["fake", "42"]
    emit({"type": "thread.started"})
    emit({"type": "turn.started"})
    errors = await asyncio.to_thread(Path("/dev/null").open, "w")
    with errors, process_handles() as owned:
        async with stdio_client(
            StdioServerParameters(command=command, args=args), errlog=errors
        ) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                if mode == "active":
                    (root / "fake.active").touch()
                    await asyncio.Event().wait()
                if not await steps(session, root, mode):
                    return
            # Stop the protocol reader before intentional server shutdown.
            # The outer transport keeps process.stdin open until after this check.
            if mode in {"terminate", "kill"}:
                assert len(owned) == 1
                await signal_mcp(root, owned[0], force=mode == "kill")
    assert marker.with_suffix(".closed").is_file()
    if mode == "evidence":
        emit({"type": "error", "message": "SECRET invalid evidence"})
    if mode == "counter":
        path = root / "fixture.json"
        counter = json.loads(path.read_text())
        counter["sibling_writes"] = 1
        path.write_text(json.dumps(counter))
    if mode == "bad_counter":
        (root / "fixture.json").write_text("{")
    emit(
        {
            "type": "item.completed",
            "item": {
                "id": "final",
                "type": "agent_message",
                "text": '{"status":"completed"}',
            },
        }
    )
    emit({"type": "turn.completed"})


if __name__ == "__main__":
    if "--version" in sys.argv:
        sys.stdout.write("codex-cli 0.171.0\n")
    elif "login" in sys.argv:
        sys.stdout.write("Logged in using ChatGPT\n")
    else:
        asyncio.run(run())
