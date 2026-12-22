# Copyright 2026 Computer Use Agent contributors

import asyncio
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError

_STAND = Path(__file__).parents[1] / "fixtures" / "selected_checkbox_stand.py"


@asynccontextmanager
async def client(path: Path, mode: str = "normal") -> AsyncIterator[ClientSession]:
    parameters = StdioServerParameters(
        command=sys.executable, args=[str(_STAND), str(path), mode]
    )
    with path.with_suffix(".stderr").open("w+") as errors:
        async with (
            asyncio.timeout(15),
            stdio_client(parameters, errlog=errors) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            await session.list_tools()
            try:
                yield session
            finally:
                await asyncio.to_thread(path.with_suffix(".release").touch)
        errors.seek(0)
        assert "SECRET" not in errors.read()
    assert path.with_suffix(".closed").is_file()


async def call(
    session: ClientSession, name: str, arguments: dict[str, object]
) -> dict[str, object]:
    result = await session.call_tool(name, arguments)
    assert not result.isError
    assert result.structuredContent is not None
    assert "SECRET" not in result.model_dump_json()
    return result.structuredContent


def wait_file(path: Path) -> None:
    deadline = time.monotonic() + 3
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert path.exists()


def test_real_sdk_roundtrip(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "count"
        async with client(path) as session:
            catalog = await session.list_tools()
            assert [tool.name for tool in catalog.tools] == ["observe", "set_checked"]
            initial = await call(session, "observe", {})
            assert set(initial) == {"snapshot_id", "element_id", "role", "checked"}
            assert initial["checked"] is False
            request = {key: initial[key] for key in ("snapshot_id", "element_id")}
            request["desired"] = True
            result = await call(session, "set_checked", request)
            assert result == {
                "status": "completed",
                "verified": True,
                "effect": "applied",
                "reason": "confirmed",
            }
            fresh = await call(session, "observe", {})
            request.update({key: fresh[key] for key in ("snapshot_id", "element_id")})
            result = await call(session, "set_checked", request)
            assert result == {
                "status": "completed",
                "verified": True,
                "effect": "not_sent",
                "reason": "already_set",
            }
            final = await call(session, "observe", {})
            assert final["checked"] is True
            assert path.read_text() == "1"

    asyncio.run(run())


def test_invalid_and_foreign_references(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "count"
        async with client(path) as session:
            observed = await call(session, "observe", {})
            base = {key: observed[key] for key in ("snapshot_id", "element_id")}
            cases = [
                {**base, "desired": 1},
                {**base, "desired": "true"},
                {**base, "snapshot_id": True, "desired": True},
                {**base, "desired": True, "verified": True},
                {**base, "desired": True, "extra": "SECRET"},
            ]
            for arguments in cases:
                result = await session.call_tool("set_checked", arguments)
                assert result.isError
                assert result.structuredContent == {"reason": "invalid_arguments"}
                assert "SECRET" not in result.model_dump_json()
            extra = await session.call_tool("observe", {"SECRET": True})
            assert extra.isError
            foreign = await call(
                session,
                "set_checked",
                {
                    "snapshot_id": str(uuid4()),
                    "element_id": str(uuid4()),
                    "desired": True,
                },
            )
            assert foreign["reason"] == "stale"
            assert not path.exists()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("mode", "reason", "error"),
    [
        ("error", "unsupported", False),
        ("unexpected", "unsupported", False),
        ("denied", "denied", False),
    ],
)
def test_adapter_errors(tmp_path: Path, mode: str, reason: str, *, error: bool) -> None:
    async def run() -> None:
        async with client(tmp_path / "count", mode) as session:
            result = await session.call_tool("observe", {})
            assert result.isError is error
            assert result.structuredContent == {"reason": reason}
            assert "SECRET" not in result.model_dump_json()
            assert not (tmp_path / "count").exists()

    asyncio.run(run())


def test_protocol_cancellation(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "count"
        async with client(path, "delayed") as session:
            observed_result = await session.send_request(
                types.ClientRequest(
                    types.CallToolRequest(
                        params=types.CallToolRequestParams(name="observe", arguments={})
                    )
                ),
                types.CallToolResult,
            )
            observed = observed_result.structuredContent
            assert observed is not None
            request = {key: observed[key] for key in ("snapshot_id", "element_id")}
            request["desired"] = True
            # SDK initialize/list_tools/observe use ids 0/1/2, this call is id 3.
            pending = asyncio.create_task(
                session.send_request(
                    types.ClientRequest(
                        types.CallToolRequest(
                            params=types.CallToolRequestParams(
                                name="set_checked", arguments=request
                            )
                        )
                    ),
                    types.CallToolResult,
                )
            )
            await asyncio.to_thread(wait_file, path)
            await session.send_notification(
                types.ClientNotification(
                    types.CancelledNotification(
                        method="notifications/cancelled",
                        params=types.CancelledNotificationParams(requestId=3),
                    )
                )
            )
            with pytest.raises(McpError, match="Request cancelled"):
                await pending
            unavailable = await call(session, "observe", {})
            assert unavailable == {"reason": "unsupported"}
            blocked = await call(session, "set_checked", request)
            assert blocked["reason"] == "stale"
            await asyncio.to_thread(path.with_suffix(".release").touch)
            await asyncio.to_thread(wait_file, path.with_suffix(".done"))
            fresh = await call(session, "observe", {})
            assert fresh["checked"] is True
            request.update({key: fresh[key] for key in ("snapshot_id", "element_id")})
            result = await call(session, "set_checked", request)
            assert result["reason"] == "already_set"
            assert path.read_text() == "1"

    asyncio.run(run())


def test_target_changed_is_t05_before_write(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "count"
        async with client(path, "changed") as session:
            observed = await call(session, "observe", {})
            await asyncio.to_thread(path.with_suffix(".changed").touch)
            request = {key: observed[key] for key in ("snapshot_id", "element_id")}
            request["desired"] = True
            result = await call(session, "set_checked", request)
            assert result == {
                "status": "failed",
                "verified": False,
                "effect": "not_sent",
                "reason": "target_changed",
            }
            assert not path.exists()

    asyncio.run(run())


def test_readonly_tree_ids_do_not_authorize_write(tmp_path: Path) -> None:
    from computer_use_agent.window_contracts import (  # noqa: PLC0415 -- tree capability fixture.
        NativeNode,
        NativeTree,
        WindowSnapshot,
    )

    tree = WindowSnapshot.from_tree(
        NativeTree((NativeNode("window", None, 0, None),), truncated=False)
    )

    async def run() -> None:
        path = tmp_path / "count"
        async with client(path) as session:
            await call(session, "observe", {})
            result = await call(
                session,
                "set_checked",
                {
                    "snapshot_id": tree.snapshot_id,
                    "element_id": tree.element_ids[0],
                    "desired": True,
                },
            )
            assert result["reason"] == "stale"
            assert not path.exists()

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["effect_error", "verifier_unexpected"])
def test_native_error_after_effect_is_unknown_and_not_retried(
    tmp_path: Path, mode: str
) -> None:
    async def run() -> None:
        path = tmp_path / "count"
        async with client(path, mode) as session:
            initial = await call(session, "observe", {})
            request = {key: initial[key] for key in ("snapshot_id", "element_id")}
            request["desired"] = True
            result = await call(session, "set_checked", request)
            assert result["reason"] == "mismatch"
            assert result["effect"] == "unknown"
            assert path.read_text() == "1"
            assert path.with_suffix(".done").is_file()
            repeated = await call(session, "set_checked", request)
            assert repeated["reason"] == "stale"
            assert repeated["effect"] == "not_sent"
            assert path.read_text() == "1"
            if mode == "verifier_unexpected":
                assert path.with_suffix(".verifier_failed").is_file()
                assert await call(session, "observe", {}) == {"reason": "unsupported"}
                assert path.read_text() == "1"
            # Permit independent reconciliation only after proving the unknown result.
            await asyncio.to_thread(path.with_suffix(".review").touch)
            fresh = await call(session, "observe", {})
            assert fresh["checked"] is True
            request.update({key: fresh[key] for key in ("snapshot_id", "element_id")})
            result = await call(session, "set_checked", request)
            assert result["reason"] == "already_set"
            assert path.read_text() == "1"

    asyncio.run(run())
