# Copyright 2026 Computer Use Agent contributors
"""Explicit real AX/MCP structural read check, without model or UI actions."""

import argparse
import asyncio
import json
import subprocess  # nosec B404 -- explicitly selected owned fixture only.
import sys
import tempfile
from pathlib import Path
from typing import Never
from uuid import UUID

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from computer_use_agent.macos import _worker
from computer_use_agent.macos_cli import _stop

MAX_NODES = 64
MAX_DEPTH = 4
MAX_CHILDREN = 16
MAX_BYTES = 32768
TTL = 10000
UUID_VERSION = 4
MAX_STATE_BYTES = 4096
_ROLES = {"window", "group", "button", "text_field", "checkbox", "other"}


def fail() -> Never:
    message = "window_smoke_validation_failed"
    raise ValueError(message)


def require(*, condition: bool) -> None:
    if not condition:
        fail()


def identifier(value: object) -> str:
    require(condition=isinstance(value, str))
    if not isinstance(value, str):
        fail()
    parsed = UUID(value)
    require(condition=parsed.version == UUID_VERSION and str(parsed) == value)
    return value


def validate_snapshot(value: object) -> set[str]:
    """Independently validate the public schema and all parent references."""
    require(condition=isinstance(value, dict))
    if not isinstance(value, dict):
        fail()
    require(condition=set(value) == {"snapshot_id", "ttl_ms", "nodes", "truncated"})
    require(condition=type(value["ttl_ms"]) is int and value["ttl_ms"] == TTL)
    require(condition=type(value["truncated"]) is bool)
    require(condition=len(json.dumps(value).encode()) <= MAX_BYTES)
    seen = {identifier(value["snapshot_id"])}
    nodes = value["nodes"]
    require(condition=isinstance(nodes, list) and 0 < len(nodes) <= MAX_NODES)
    if not isinstance(nodes, list):
        fail()
    depths: dict[str, int] = {}
    roles: dict[str, str] = {}
    siblings: set[tuple[str | None, int]] = set()
    for position, node in enumerate(nodes):
        require(condition=isinstance(node, dict))
        if not isinstance(node, dict):
            fail()
        require(
            condition=set(node)
            == {"element_id", "role", "parent_id", "index", "enabled"}
        )
        ref = identifier(node["element_id"])
        require(condition=ref not in seen)
        require(condition=isinstance(node["role"], str) and node["role"] in _ROLES)
        require(condition=node["enabled"] is None or type(node["enabled"]) is bool)
        require(
            condition=type(node["index"]) is int and 0 <= node["index"] < MAX_CHILDREN
        )
        parent = node["parent_id"]
        if position == 0:
            require(
                condition=parent is None
                and node["role"] == "window"
                and node["index"] == 0
            )
            depth = 0
        else:
            parent = identifier(parent)
            require(condition=parent in depths and node["role"] != "window")
            require(condition=roles[parent] != "text_field")
            depth = depths[parent] + 1
        require(
            condition=depth <= MAX_DEPTH and (parent, node["index"]) not in siblings
        )
        siblings.add((parent, node["index"]))
        depths[ref] = depth
        roles[ref] = node["role"]
        seen.add(ref)
    return seen


def valid_state(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"writes"}
        and type(value["writes"]) is int
        and value["writes"] == 0
    )


def untouched(path: Path) -> bool:
    with path.open("rb") as stream:
        raw = stream.read(MAX_STATE_BYTES)
    return len(raw) < MAX_STATE_BYTES and valid_state(json.loads(raw))


async def check(session: ClientSession) -> None:
    await session.initialize()
    catalog = await session.list_tools()
    require(condition=[tool.name for tool in catalog.tools] == ["observe_window"])
    references: set[str] = set()
    for _ in range(2):
        result = await session.call_tool("observe_window", {})
        require(condition=not result.isError and result.structuredContent is not None)
        value = result.structuredContent
        current = validate_snapshot(value)
        require(condition=not current & references)
        references.update(current)
        if value is not None:
            roles = {node["role"] for node in value["nodes"]}
            require(
                condition={"window", "group", "button", "text_field", "checkbox"}
                <= roles
            )
            require(condition=value["truncated"] is False)


async def run(executable: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="cua-window-smoke-") as directory:
        root = Path(directory)
        state = root / "state.json"
        # Ownership is retained before the first cancellation point.
        child = subprocess.Popen(  # noqa: ASYNC220,S603 # nosec B603
            [str(executable), "--state-file", str(state)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(30):
                while not state.is_file():
                    require(condition=child.poll() is None)
                    await asyncio.sleep(0.01)
                require(condition=await asyncio.to_thread(untouched, state))
                parameters = StdioServerParameters(
                    command=sys.executable,
                    args=[
                        "-m",
                        "computer_use_agent.window_cli",
                        "--pid",
                        str(child.pid),
                        "--window-index",
                        "0",
                        "--allow-selected-window",
                    ],
                )
                errors = await asyncio.to_thread(Path("/dev/null").open, "w")
                with errors:
                    async with (
                        stdio_client(parameters, errlog=errors) as (reader, writer),
                        ClientSession(reader, writer) as session,
                    ):
                        await check(session)
                require(condition=child.poll() is None)
                require(condition=await asyncio.to_thread(untouched, state))
        finally:
            await _worker(lambda: _stop(child))


class Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "window_smoke_invalid_arguments\n")


def main(argv: list[str] | None = None) -> None:
    parser = Parser()
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--allow-test-window", action="store_true", required=True)
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.exit(1, "window_smoke_unsupported_platform\n")
    try:
        asyncio.run(run(args.test_app.resolve(strict=True)))
    except Exception:  # noqa: BLE001 -- never expose private paths or native/SDK diagnostics.
        parser.exit(1, "window_smoke_failed\n")
    sys.stdout.write("window_smoke_passed\n")


if __name__ == "__main__":
    main()
