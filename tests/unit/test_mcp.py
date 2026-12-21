# Copyright 2026 Computer Use Agent contributors

import asyncio
import re
import sys
import time
from typing import cast

import pytest
from mcp import types

from computer_use_agent.demo import DemoCheckbox, main
from computer_use_agent.execution import Reading, Session
from computer_use_agent.mcp_stdio import build_server, dispatch


class Stand:
    def __init__(self) -> None:
        self.checked = False
        self.writes = 0
        self.error = False
        self.cancelled_read = False

    def allowed(self) -> bool:
        return True

    async def read(self) -> Reading:
        if self.cancelled_read:
            raise asyncio.CancelledError
        if self.error:
            message = "SECRET-WINDOW-TITLE"
            raise RuntimeError(message)
        return Reading("SECRET-WINDOW-TITLE", self.checked)

    async def write(self, identity: str, *, desired: bool) -> bool:
        self.writes += 1
        self.checked = desired
        return True


def session(stand: Stand) -> Session:
    return Session(stand, stand, stand, stand, time.monotonic)


def test_catalog() -> None:
    async def run() -> None:
        server = build_server(session(Stand()))
        request = types.ListToolsRequest(method="tools/list")
        response = await server.request_handlers[types.ListToolsRequest](request)
        tools = cast("types.ListToolsResult", response.root).tools
        assert [tool.name for tool in tools] == ["observe", "set_checked"]
        assert all(tool.inputSchema["additionalProperties"] is False for tool in tools)
        pattern = tools[1].inputSchema["properties"]["snapshot_id"]["pattern"]
        assert re.fullmatch(pattern, "bd3d8585-be45-4fdc-bcbe-62e887db2151")
        assert not re.fullmatch(pattern, "BD3D8585-BE45-4FDC-BCBE-62E887DB2151")
        assert not re.fullmatch(pattern, "bd3d8585-be45-1fdc-bcbe-62e887db2151")

    asyncio.run(run())


@pytest.mark.parametrize("arguments", [{"desired": 1}, {"extra": "SECRET"}, []])
def test_invalid_observe(arguments: object) -> None:
    async def run() -> None:
        result = await dispatch(session(Stand()), "observe", arguments)
        assert result.isError
        assert result.structuredContent == {"reason": "invalid_arguments"}
        assert "SECRET" not in result.model_dump_json()

    asyncio.run(run())


def test_error_sanitized() -> None:
    async def run() -> None:
        stand = Stand()
        stand.error = True
        result = await dispatch(session(stand), "observe", {})
        assert result.isError
        assert result.structuredContent == {"reason": "internal_error"}
        assert "SECRET" not in result.model_dump_json()

    asyncio.run(run())


def test_unknown_tool() -> None:
    async def run() -> None:
        result = await dispatch(session(Stand()), "SECRET", {})
        assert result.isError
        assert result.structuredContent == {"reason": "unknown_tool"}

    asyncio.run(run())


def test_demo_requires_explicit_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["computer-use-agent-demo"])
    with pytest.raises(SystemExit) as caught:
        main()
    usage_error = 2
    assert caught.value.code == usage_error


def test_demo_adapter() -> None:
    async def run() -> None:
        demo = DemoCheckbox()
        assert demo.allowed()
        assert (await demo.read()).checked is False
        assert not await demo.write("foreign", desired=True)
        assert await demo.write("demo-checkbox", desired=True)
        assert (await demo.read()).checked is True

    asyncio.run(run())


def test_local_cancellation_result_preserved() -> None:
    async def run() -> None:
        stand = Stand()
        core = session(stand)
        observed = await core.observe()
        stand.cancelled_read = True
        server = build_server(core)
        request = types.CallToolRequest(
            params=types.CallToolRequestParams(
                name="set_checked",
                arguments={
                    "snapshot_id": observed["snapshot_id"],
                    "element_id": observed["element_id"],
                    "desired": True,
                },
            )
        )
        response = await server.request_handlers[types.CallToolRequest](request)
        result = cast("types.CallToolResult", response.root)
        assert result.structuredContent == {
            "status": "cancelled",
            "verified": False,
            "effect": "not_sent",
            "reason": "cancelled",
        }
        assert stand.writes == 0

    asyncio.run(run())
