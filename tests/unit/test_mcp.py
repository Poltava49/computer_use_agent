import asyncio
import time
from typing import cast

import pytest
from mcp import types

from computer_use_agent.execution import Reading, Session
from computer_use_agent.mcp_stdio import build_server, dispatch


class Stand:
    def __init__(self) -> None:
        self.checked = False
        self.writes = 0
        self.error = False

    def allowed(self) -> bool:
        return True

    async def read(self) -> Reading:
        if self.error:
            raise RuntimeError("SECRET-WINDOW-TITLE")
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
