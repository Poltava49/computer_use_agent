# Copyright 2026 Computer Use Agent contributors

import asyncio
import json
import runpy
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

_TESTS = Path(__file__).parents[1]
_STAND = _TESTS / "fixtures" / "catalog_stand.py"


@pytest.mark.parametrize("mutation", ["normal", "reorder"])
def test_catalog_review_sdk_roundtrip(tmp_path: Path, mutation: str) -> None:
    check = cast(
        "Callable[[ClientSession], Awaitable[None]]",
        runpy.run_path(str(_TESTS / "manual" / "selected_checkbox_smoke.py"))["check"],
    )

    async def run() -> None:
        path = tmp_path / "count"
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[str(_STAND), str(path), "fake", "42", mutation],
        )
        with path.with_suffix(".stderr").open("w+") as errors:
            async with (
                asyncio.timeout(15),
                stdio_client(parameters, errlog=errors) as (reader, writer),
                ClientSession(reader, writer) as session,
            ):
                await check(session)
            errors.seek(0)
            assert "SECRET" not in errors.read()
        assert json.loads(path.read_text()) == {
            "selected_writes": 1,
            "sibling_writes": 0,
        }
        assert path.with_suffix(".closed").is_file()

    asyncio.run(run())


def test_catalog_replacement_never_starts_mcp(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "count"
        child: asyncio.subprocess.Process | None = None
        try:
            async with asyncio.timeout(15):
                child = await asyncio.create_subprocess_exec(
                    sys.executable,
                    str(_STAND),
                    str(path),
                    "fake",
                    "42",
                    "replace",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out, errors = await child.communicate()
                assert child.returncode == 1
                assert out == b""
                assert errors == b"catalog_stand_failed\n"
                assert not path.with_suffix(".served").exists()
                assert json.loads(path.read_text()) == {
                    "selected_writes": 0,
                    "sibling_writes": 0,
                }
                assert path.with_suffix(".closed").is_file()
        finally:
            if child is not None and child.returncode is None:
                child.kill()
                await child.wait()

    asyncio.run(run())
