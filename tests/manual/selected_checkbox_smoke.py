# Copyright 2026 Computer Use Agent contributors
"""Explicit real AX/MCP action check using independent owned-fixture counters."""

import argparse
import asyncio
import json
import os
import pty
import re
import select
import subprocess  # nosec B404 -- explicitly selected owned fixture only.
import sys
import tempfile
import time
from pathlib import Path
from typing import Never
from uuid import UUID

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from computer_use_agent.macos import _worker
from computer_use_agent.macos_cli import _stop

_MAX_STATE = 4096
_UUID_VERSION = 4


def fail() -> Never:
    message = "selected_checkbox_smoke_validation_failed"
    raise ValueError(message)


def require(*, condition: bool) -> None:
    if not condition:
        fail()


def valid_state(value: object, *, applied: bool = True) -> bool:
    if not isinstance(value, dict) or set(value) != {
        "selected_checked",
        "sibling_checked",
        "selected_writes",
        "sibling_writes",
        "forbidden_actions",
    }:
        return False
    return (
        value["selected_checked"] is applied
        and value["sibling_checked"] is False
        and all(
            type(value[key]) is int
            for key in ("selected_writes", "sibling_writes", "forbidden_actions")
        )
        and value["selected_writes"] == int(applied)
        and value["sibling_writes"] == 0
        and value["forbidden_actions"] == 0
    )


def counter_matches(path: Path, *, applied: bool) -> bool:
    with path.open("rb") as stream:
        raw = stream.read(_MAX_STATE)
    return len(raw) < _MAX_STATE and valid_state(json.loads(raw), applied=applied)


async def call(
    session: ClientSession, name: str, arguments: dict[str, object]
) -> dict[str, object]:
    result = await session.call_tool(name, arguments)
    require(condition=not result.isError and result.structuredContent is not None)
    if result.structuredContent is None:
        fail()
    return result.structuredContent


def references(value: dict[str, object], *, checked: bool) -> tuple[str, str]:
    require(condition=set(value) == {"snapshot_id", "element_id", "role", "checked"})
    require(condition=value["role"] == "checkbox" and value["checked"] is checked)
    result: list[str] = []
    for key in ("snapshot_id", "element_id"):
        item = value[key]
        if not isinstance(item, str):
            fail()
        parsed = UUID(item)
        require(condition=parsed.version == _UUID_VERSION and str(parsed) == item)
        result.append(item)
    require(condition=result[0] != result[1])
    return result[0], result[1]


async def check(session: ClientSession) -> None:
    await session.initialize()
    catalog = await session.list_tools()
    require(
        condition=[tool.name for tool in catalog.tools] == ["observe", "set_checked"]
    )
    initial = references(await call(session, "observe", {}), checked=False)
    require(
        condition=await call(
            session,
            "set_checked",
            {
                "snapshot_id": initial[0],
                "element_id": initial[1],
                "desired": True,
            },
        )
        == {
            "status": "completed",
            "verified": True,
            "effect": "applied",
            "reason": "confirmed",
        }
    )
    fresh = references(await call(session, "observe", {}), checked=True)
    require(condition=not set(initial) & set(fresh))
    require(
        condition=await call(
            session,
            "set_checked",
            {
                "snapshot_id": fresh[0],
                "element_id": fresh[1],
                "desired": True,
            },
        )
        == {
            "status": "completed",
            "verified": True,
            "effect": "not_sent",
            "reason": "already_set",
        }
    )
    final = references(await call(session, "observe", {}), checked=True)
    require(condition=not set(final) & (set(initial) | set(fresh)))


def confirm_review(master: int, *, picker: bool = False) -> None:
    """Answer only the isolated fixture's bounded private PTY challenge."""
    deadline = time.monotonic() + 5
    raw = bytearray()
    picked = not picker
    while time.monotonic() < deadline:
        readable, _, _ = select.select(
            [master], [], [], max(0, deadline - time.monotonic())
        )
        require(condition=bool(readable))
        raw.extend(os.read(master, 2048))
        require(condition=len(raw) < _MAX_STATE)
        if not picked and b"Reply PICK N" in raw:
            require(condition=b'"index": 0' in raw and b'"index": 1' in raw)
            os.write(master, b"PICK 0\n")
            picked = True
            raw.clear()
            deadline = time.monotonic() + 5
            continue
        match = re.search(rb"CONFIRM ([0-9a-f-]{36})", raw)
        if match:
            require(condition=picked)
            os.write(master, match.group(0) + b"\n")
            return
    fail()


async def finish_confirmation(confirmation: asyncio.Task[object] | None) -> bool:
    """Drain the bounded terminal reader despite repeated cancellation."""
    cancelled = False
    if confirmation is not None:
        while not confirmation.done():
            try:
                await asyncio.shield(confirmation)
            except asyncio.CancelledError:
                cancelled = True
            except Exception:  # noqa: BLE001 -- preserve cleanup after fixture failure.
                break
        if not confirmation.cancelled():
            confirmation.exception()
    return cancelled


def transport_arguments(
    pid: int, state: Path, slave: int, *, review: bool, catalog: bool, picker: bool
) -> tuple[list[str], Path | None]:
    """Select only fixed owned-fixture entrypoints for explicit manual modes."""
    fixtures = Path(__file__).parents[1] / "fixtures"
    if picker:
        marker = state.with_suffix(".picker")
        return [
            str(fixtures / "picker_stand.py"),
            os.ttyname(slave),
            str(marker),
            "real",
            str(pid),
            "normal",
        ], marker
    if review:
        return [
            str(fixtures / "checkbox_review_stand.py"),
            os.ttyname(slave),
            str(state),
            "real",
            str(pid),
        ], state
    if catalog:
        marker = state.with_suffix(".catalog")
        return [
            str(fixtures / "catalog_stand.py"),
            str(marker),
            "real",
            str(pid),
            "normal",
        ], marker
    return [
        "-m",
        "computer_use_agent.selected_checkbox_cli",
        "--pid",
        str(pid),
        "--window-index",
        "0",
        "--checkbox-path",
        "0/0",
        "--allow-checkbox-write",
    ], None


async def transport(
    pid: int, state: Path, *, review: bool, catalog: bool = False, picker: bool = False
) -> None:
    """Use a private test terminal only for the optional local review path."""
    master = slave = -1
    confirmation: asyncio.Task[object] | None = None
    try:
        if review or picker:
            master, slave = pty.openpty()
            confirmation = asyncio.create_task(
                _worker(lambda: confirm_review(master, picker=picker))
            )
        args, marker = transport_arguments(
            pid, state, slave, review=review, catalog=catalog, picker=picker
        )
        parameters = StdioServerParameters(command=sys.executable, args=args)
        errors = await asyncio.to_thread(Path("/dev/null").open, "w")
        with errors:
            async with (
                stdio_client(parameters, errlog=errors) as (reader, writer),
                ClientSession(reader, writer) as session,
            ):
                if confirmation is not None:
                    await asyncio.shield(confirmation)
                await check(session)
                if marker is not None:
                    require(condition=marker.with_suffix(".served").is_file())
    finally:
        cancelled = await finish_confirmation(confirmation)
        if master >= 0:
            os.close(master)
        if slave >= 0:
            os.close(slave)
        if cancelled:
            raise asyncio.CancelledError


async def run(
    executable: Path,
    *,
    review: bool = False,
    catalog: bool = False,
    picker: bool = False,
) -> None:
    with tempfile.TemporaryDirectory(prefix="cua-checkbox-smoke-") as directory:
        state = Path(directory) / "state.json"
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
                require(
                    condition=await asyncio.to_thread(
                        counter_matches, state, applied=False
                    )
                )
                await transport(
                    child.pid, state, review=review, catalog=catalog, picker=picker
                )
                require(condition=child.poll() is None)
                require(
                    condition=await asyncio.to_thread(
                        counter_matches, state, applied=True
                    )
                )
        finally:
            await _worker(lambda: _stop(child))


class Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "selected_checkbox_smoke_invalid_arguments\n")


def main(argv: list[str] | None = None) -> None:
    parser = Parser()
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--allow-test-window", action="store_true", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--local-review", action="store_true")
    mode.add_argument("--catalog", action="store_true")
    mode.add_argument("--picker", action="store_true")
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.exit(1, "selected_checkbox_smoke_unsupported_platform\n")
    try:
        asyncio.run(
            run(
                args.test_app.resolve(strict=True),
                review=args.local_review,
                catalog=args.catalog,
                picker=args.picker,
            )
        )
    except Exception:  # noqa: BLE001 -- never expose raw UI data or private paths.
        parser.exit(1, "selected_checkbox_smoke_failed\n")
    sys.stdout.write("selected_checkbox_smoke_passed\n")


if __name__ == "__main__":
    main()
