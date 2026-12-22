# Copyright 2026 Computer Use Agent contributors
import asyncio
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

_STAND = Path(__file__).parents[1] / "fixtures/window_stand.py"


def wait_ready(gate: Path) -> None:
    deadline = time.monotonic() + 5
    while not gate.with_suffix(".ready").exists():
        if time.monotonic() >= deadline:
            message = "fixture_not_ready"
            raise TimeoutError(message)
        time.sleep(0.01)


@asynccontextmanager
async def client(gate: Path, mode: str = "normal") -> AsyncIterator[ClientSession]:
    params = StdioServerParameters(
        command=sys.executable, args=[str(_STAND), mode, str(gate)]
    )
    with gate.with_suffix(".stderr").open("w+") as errors:
        async with (
            asyncio.timeout(15),
            stdio_client(params, errlog=errors) as (read, write),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            try:
                yield session
            finally:
                await asyncio.to_thread(gate.touch)
        errors.seek(0)
        assert "SECRET" not in errors.read()
    assert gate.with_suffix(".closed").is_file()


def test_window_stdio_contract_and_old_api_isolation(tmp_path: Path) -> None:
    async def run() -> None:
        async with client(tmp_path / "gate") as session:
            catalog = await session.list_tools()
            assert [tool.name for tool in catalog.tools] == ["observe_window"]
            result = await session.call_tool("observe_window", {})
            assert not result.isError
            assert result.structuredContent is not None
            assert set(result.structuredContent) == {
                "snapshot_id",
                "ttl_ms",
                "nodes",
                "truncated",
            }
            assert "SECRET" not in result.model_dump_json()
            for name, args in [("observe_window", {"pid": 42}), ("set_checked", {})]:
                rejected = await session.call_tool(name, args)
                assert rejected.isError
                assert rejected.structuredContent == {
                    "reason": "invalid_arguments"
                    if name == "observe_window"
                    else "unknown_tool"
                }

    asyncio.run(run())


@pytest.mark.parametrize(
    ("mode", "reason"), [("denied", "denied"), ("unexpected", "internal_error")]
)
def test_window_stdio_errors(tmp_path: Path, mode: str, reason: str) -> None:
    async def run() -> None:
        async with client(tmp_path / "gate", mode) as session:
            result = await session.call_tool("observe_window", {})
            assert result.isError
            assert result.structuredContent == {"reason": reason}
            assert "SECRET" not in result.model_dump_json()

    asyncio.run(run())


def test_window_stdio_cancellation_is_owned_by_sdk(tmp_path: Path) -> None:
    async def run() -> None:
        gate = tmp_path / "gate"
        async with client(gate, "delayed") as session:
            pending = asyncio.create_task(
                session.send_request(
                    types.ClientRequest(
                        types.CallToolRequest(
                            params=types.CallToolRequestParams(
                                name="observe_window", arguments={}
                            )
                        )
                    ),
                    types.CallToolResult,
                )
            )
            await asyncio.to_thread(wait_ready, gate)
            await session.send_notification(
                types.ClientNotification(
                    types.CancelledNotification(
                        method="notifications/cancelled",
                        params=types.CancelledNotificationParams(requestId=1),
                    )
                )
            )
            with pytest.raises(McpError, match="Request cancelled"):
                await pending
            blocked = await session.call_tool("observe_window", {})
            assert blocked.isError
            assert blocked.structuredContent == {"reason": "busy"}

    asyncio.run(run())
