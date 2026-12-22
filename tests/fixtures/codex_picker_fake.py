# Copyright 2026 Computer Use Agent contributors
"""Offline Codex process double using the actual MCP picker transport."""

import asyncio
import json
import sys
import tomllib
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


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
    with errors:
        async with (
            stdio_client(
                StdioServerParameters(command=command, args=args), errlog=errors
            ) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            if mode == "active":
                (root / "fake.active").touch()
                await asyncio.Event().wait()
            if not await steps(session, root, mode):
                return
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
