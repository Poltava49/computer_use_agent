# Copyright 2026 Computer Use Agent contributors

"""MCP stdio boundary with strict core validation and sanitized diagnostics."""

import asyncio
import json
import logging

from mcp import types
from mcp.server.lowlevel import Server

from computer_use_agent.contracts import ObserveRequest
from computer_use_agent.execution import Session
from computer_use_agent.stdio_input import stdio_server

_UUID4 = r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"


def _response(value: dict[str, object], *, error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(value))],
        structuredContent=value,
        isError=error,
    )


async def dispatch(
    session: Session, name: str, arguments: object
) -> types.CallToolResult:
    """Validate complete input before I/O and expose only public core results."""
    if name not in {"observe", "set_checked"}:
        return _response({"reason": "unknown_tool"}, error=True)
    try:
        if name == "observe":
            ObserveRequest.from_dict(arguments)
            request = None
        else:
            request = session.request(arguments)
    except ValueError:
        return _response({"reason": "invalid_arguments"}, error=True)
    try:
        value = (
            await session.observe()
            if request is None
            else (await session.set_checked(request, asyncio.Event())).to_dict()
        )
    except Exception:  # noqa: BLE001 -- SDK otherwise serializes private exception text.
        return _response({"reason": "internal_error"}, error=True)
    return _response(value)


def build_server(session: Session) -> Server[None]:
    """Bind one trusted Session to exactly two tools without widening its policy."""
    server: Server[None] = Server("computer-use-agent")

    async def list_tools(_request: types.ListToolsRequest) -> types.ServerResult:
        tools = [
            types.Tool(
                name="observe",
                description="Read the selected checkbox in the authorized session.",
                inputSchema={
                    "type": "object",
                    "properties": {},
                    "additionalProperties": False,
                },
            ),
            types.Tool(
                name="set_checked",
                description="Set the selected checkbox to an explicit boolean state.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "snapshot_id": {"type": "string", "pattern": _UUID4},
                        "element_id": {"type": "string", "pattern": _UUID4},
                        "desired": {"type": "boolean"},
                    },
                    "required": ["snapshot_id", "element_id", "desired"],
                    "additionalProperties": False,
                },
            ),
        ]

        return types.ServerResult(types.ListToolsResult(tools=tools))

    async def call_tool(request: types.CallToolRequest) -> types.ServerResult:
        result = await dispatch(session, request.params.name, request.params.arguments)
        # Session records cancellation as unknown. The SDK owns the wire response.
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            raise asyncio.CancelledError
        return types.ServerResult(result)

    # Register typed raw handlers. SDK decorators echo validation/exception text.
    server.request_handlers[types.ListToolsRequest] = list_tools
    server.request_handlers[types.CallToolRequest] = call_tool
    return server


async def serve(session: Session) -> None:
    """Serve protocol messages on stdio without logging private SDK diagnostics."""
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        server = build_server(session)
        async with stdio_server() as (reader, writer):
            await server.run(reader, writer, server.create_initialization_options())
    finally:
        logging.disable(previous)
