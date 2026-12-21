# Copyright 2026 Computer Use Agent contributors
import asyncio
from typing import TYPE_CHECKING, cast

from mcp import types

from computer_use_agent.window_mcp import build_server, dispatch

if TYPE_CHECKING:
    from computer_use_agent.window_session import WindowSession


class Session:
    def __init__(self) -> None:
        self.calls = 0
        self.error = False

    async def observe(self) -> dict[str, object]:
        self.calls += 1
        if self.error:
            message = "SECRET private path"
            raise RuntimeError(message)
        return {"snapshot_id": "safe"}


def test_catalog_is_read_only() -> None:
    async def run() -> None:
        server = build_server(cast("WindowSession", Session()))
        result = await server.request_handlers[types.ListToolsRequest](
            types.ListToolsRequest(method="tools/list")
        )
        tool = cast("types.ListToolsResult", result.root).tools[0]
        assert tool.name == "observe_window"
        assert tool.inputSchema["additionalProperties"] is False
        assert tool.annotations is not None
        assert tool.annotations.readOnlyHint is True
        assert tool.annotations.destructiveHint is False
        assert tool.annotations.openWorldHint is False

    asyncio.run(run())


def test_invalid_input_never_reads() -> None:
    async def run() -> None:
        session = Session()
        for name, args in [
            ("observe_window", {"pid": 42}),
            ("set_checked", {}),
            ("observe_window", []),
        ]:
            result = await dispatch(cast("WindowSession", session), name, args)
            assert result.isError
        assert session.calls == 0
        session.error = True
        result = await dispatch(cast("WindowSession", session), "observe_window", {})
        assert result.structuredContent == {"reason": "internal_error"}
        assert "SECRET" not in result.model_dump_json()

    asyncio.run(run())
