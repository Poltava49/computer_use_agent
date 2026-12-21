# Copyright 2026 Computer Use Agent contributors

"""Run the separately authorized real-window smoke check, never during CI."""

import argparse
import asyncio
import json
import sys
import tempfile
from pathlib import Path
from typing import Never

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_MAX_STATE_BYTES = 4096


class Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "macos_smoke_invalid_arguments\n")


def valid_state(value: object) -> bool:
    return (
        isinstance(value, dict)
        and set(value) == {"checked", "writes"}
        and value["checked"] is True
        and type(value["writes"]) is int
        and value["writes"] == 1
    )


def counter_matches(path: Path) -> bool:
    with path.open("rb") as stream:
        raw = stream.read(_MAX_STATE_BYTES)
    return len(raw) < _MAX_STATE_BYTES and valid_state(json.loads(raw))


def require(*, condition: bool) -> None:
    # This runner also validates when Python is invoked with optimization enabled.
    if not condition:
        message = "macos_smoke_validation_failed"
        raise ValueError(message)


async def call(
    session: ClientSession, name: str, arguments: dict[str, object]
) -> dict[str, object]:
    result = await session.call_tool(name, arguments)
    require(condition=not result.isError)
    if result.structuredContent is None:
        message = "macos_smoke_missing_result"
        raise ValueError(message)
    return result.structuredContent


async def check(session: ClientSession, state: Path) -> None:
    await session.initialize()
    catalog = await session.list_tools()
    require(
        condition=[tool.name for tool in catalog.tools] == ["observe", "set_checked"]
    )
    initial = await call(session, "observe", {})
    require(condition=initial["checked"] is False)
    request = {key: initial[key] for key in ("snapshot_id", "element_id")}
    request["desired"] = True
    require(
        condition=await call(session, "set_checked", request)
        == {
            "status": "completed",
            "verified": True,
            "effect": "applied",
            "reason": "confirmed",
        }
    )
    fresh = await call(session, "observe", {})
    request.update({key: fresh[key] for key in ("snapshot_id", "element_id")})
    require(
        condition=await call(session, "set_checked", request)
        == {
            "status": "completed",
            "verified": True,
            "effect": "not_sent",
            "reason": "already_set",
        }
    )
    require(condition=(await call(session, "observe", {}))["checked"] is True)
    require(condition=await asyncio.to_thread(counter_matches, state))


async def run(executable: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="cua-live-smoke-") as directory:
        root = Path(directory)
        state = root / "state.json"
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                "-m",
                "computer_use_agent.macos_cli",
                "--test-app",
                str(executable),
                "--allow-test-window",
                "--state-file",
                str(state),
            ],
        )
        with (root / "stderr").open("w") as errors:
            async with (
                asyncio.timeout(30),
                stdio_client(parameters, errlog=errors) as (reader, writer),
                ClientSession(reader, writer) as session,
            ):
                await check(session, state)


def main(argv: list[str] | None = None) -> None:
    parser = Parser(description="Explicit real-window macOS smoke check")
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--allow-test-window", action="store_true", required=True)
    arguments = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.exit(1, "macos_smoke_unsupported_platform\n")
    try:
        executable = arguments.test_app.resolve(strict=True)
        asyncio.run(run(executable))
    except Exception:  # noqa: BLE001 -- never print private CLI paths or SDK exceptions.
        parser.exit(1, "macos_smoke_failed\n")
    sys.stdout.write("macos_smoke_pass\n")


if __name__ == "__main__":
    main()
