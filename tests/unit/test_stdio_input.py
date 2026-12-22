# Copyright 2026 Computer Use Agent contributors
"""Production stdin compatibility beyond pipes."""

import asyncio
import os
from pathlib import Path

import pytest

from computer_use_agent.stdio_input import pipe_input


@pytest.mark.parametrize("kind", ["file", "null"])
def test_seekable_or_null_stdin_eof_keeps_original_open(
    tmp_path: Path, kind: str
) -> None:
    async def run() -> None:
        path = tmp_path / "input"
        path.write_bytes(b"first\nlast\xff")
        fd = os.open(path if kind == "file" else os.devnull, os.O_RDONLY)
        receipts: list[bool] = []
        try:
            async with pipe_input(
                fd, on_closed=lambda: receipts.append(True)
            ) as source:
                duplicate = source.fileno
                lines = [line async for line in source]
            assert lines == (["first\n", "last\ufffd"] if kind == "file" else [])
            assert receipts == [True]
            with pytest.raises(OSError, match="Bad file descriptor"):
                os.fstat(duplicate)
            os.fstat(fd)
        finally:
            os.close(fd)

    asyncio.run(run())


def test_regular_input_cancellation_closes_duplicate(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "input"
        path.write_bytes(b"first\nsecond\n")
        fd = os.open(path, os.O_RDONLY)
        descriptors: list[int] = []
        receipts: list[bool] = []
        entered = asyncio.Event()

        async def consume() -> None:
            async with pipe_input(
                fd, on_closed=lambda: receipts.append(True)
            ) as source:
                descriptors.append(source.fileno)
                entered.set()
                await anext(source)

        task = asyncio.create_task(consume())
        try:
            await entered.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert receipts == [True]
            for duplicate in descriptors:
                with pytest.raises(OSError, match="Bad file descriptor"):
                    os.fstat(duplicate)
            os.fstat(fd)
        finally:
            os.close(fd)

    asyncio.run(run())


def test_regular_input_bounds_unterminated_line(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "input"
        path.write_bytes(b"a" * 65537)
        fd = os.open(path, os.O_RDONLY)
        receipts: list[bool] = []
        try:
            async with pipe_input(
                fd, on_closed=lambda: receipts.append(True)
            ) as source:
                with pytest.raises(ValueError, match="input_line_too_long"):
                    await anext(source)
            assert receipts == [True]
            os.fstat(fd)
        finally:
            os.close(fd)

    asyncio.run(run())
