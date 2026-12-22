# Copyright 2026 Computer Use Agent contributors
"""Read-only selected-window MCP boundary with sanitized errors."""

import asyncio
import json
import logging

from mcp import types
from mcp.server.lowlevel import Server

from computer_use_agent.contracts import ObserveRequest
from computer_use_agent.stdio_input import stdio_server
from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_session import WindowSession


def _response(value: dict[str, object], *, error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(value))],
        structuredContent=value,
        isError=error,
    )


async def dispatch(
    session: WindowSession, name: str, arguments: object
) -> types.CallToolResult:
    """Reject configuration through tools and expose only public snapshot data."""
    if name != "observe_window":
        return _response({"reason": "unknown_tool"}, error=True)
    try:
        ObserveRequest.from_dict(arguments)
    except ValueError:
        return _response({"reason": "invalid_arguments"}, error=True)
    try:
        value = await session.observe()
    except WindowReadError as error:
        return _response({"reason": error.reason}, error=True)
    except Exception:  # noqa: BLE001 -- never serialize native exception text.
        return _response({"reason": "internal_error"}, error=True)
    return _response(value)


def build_server(session: WindowSession) -> Server[None]:
    """Publish one read-only tool bound to a locally selected window."""
    server: Server[None] = Server("computer-use-agent-window")

    async def list_tools(_request: types.ListToolsRequest) -> types.ServerResult:
        return types.ServerResult(
            types.ListToolsResult(
                tools=[
                    types.Tool(
                        name="observe_window",
                        description="Read the locally authorized window structure.",
                        inputSchema={
                            "type": "object",
                            "properties": {},
                            "additionalProperties": False,
                        },
                        annotations=types.ToolAnnotations(
                            readOnlyHint=True,
                            destructiveHint=False,
                            idempotentHint=True,
                            openWorldHint=False,
                        ),
                    )
                ]
            )
        )

    async def call_tool(request: types.CallToolRequest) -> types.ServerResult:
        result = await dispatch(session, request.params.name, request.params.arguments)
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise asyncio.CancelledError
        return types.ServerResult(result)

    server.request_handlers[types.ListToolsRequest] = list_tools
    server.request_handlers[types.CallToolRequest] = call_tool
    return server


async def serve(session: WindowSession) -> None:
    """Keep stdout for protocol messages and suppress private SDK diagnostics."""
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        server = build_server(session)
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())
    finally:
        logging.disable(previous)
