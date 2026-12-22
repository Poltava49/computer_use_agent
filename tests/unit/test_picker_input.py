# Copyright 2026 Computer Use Agent contributors
import asyncio
import importlib.util
import os
from pathlib import Path
from types import ModuleType

import pytest


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "picker_input", Path(__file__).parents[1] / "fixtures/picker_input.py"
    )
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_utf8_replacement_eof_and_owned_fd() -> None:
    async def run() -> None:
        module = load()
        read, write = os.pipe()
        try:
            async with module.pipe_input(read) as source:
                duplicate = source.fileno
                os.write(write, b"first\n\xfflast")
                os.close(write)
                write = -1
                assert [line async for line in source] == ["first\n", "\ufffdlast"]
            with pytest.raises(OSError, match="Bad file descriptor"):
                os.fstat(duplicate)
            os.fstat(read)
        finally:
            os.close(read)
            if write >= 0:
                os.close(write)

    asyncio.run(run())


def test_cancelled_read_does_not_leave_worker_or_fd() -> None:
    async def run() -> None:
        module = load()
        read, write = os.pipe()
        descriptors = []
        entered = asyncio.Event()
        receipts: list[bool] = []

        async def blocked() -> None:
            async with module.pipe_input(
                read, on_closed=lambda: receipts.append(True)
            ) as source:
                descriptors.append(source.fileno)
                entered.set()
                await anext(source)

        task = asyncio.create_task(blocked())
        try:
            await entered.wait()
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert receipts == [True]
            for fd in descriptors:
                with pytest.raises(OSError, match="Bad file descriptor"):
                    os.fstat(fd)
            os.fstat(read)
        finally:
            os.close(read)
            os.close(write)

    asyncio.run(run())


def test_connect_error_closes_duplicate(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        module = load()
        read, write = os.pipe()
        duplicates = []
        original = os.dup

        def duplicate(fd: int) -> int:
            value = original(fd)
            duplicates.append(value)
            return value

        async def fail(*_args: object) -> None:
            message = "connect_failed"
            raise OSError(message)

        monkeypatch.setattr(module.os, "dup", duplicate)
        monkeypatch.setattr(asyncio.get_running_loop(), "connect_read_pipe", fail)
        try:
            with pytest.raises(OSError, match="connect_failed"):
                async with module.pipe_input(read):
                    pytest.fail("must not enter")
            for fd in duplicates:
                with pytest.raises(OSError, match="Bad file descriptor"):
                    os.fstat(fd)
            os.fstat(read)
        finally:
            os.close(read)
            os.close(write)

    asyncio.run(run())


def test_owned_fd_closed_on_body_error() -> None:
    async def run() -> None:
        module = load()
        read, write = os.pipe()
        duplicate = -1
        try:

            async def fail() -> None:
                nonlocal duplicate
                async with module.pipe_input(read) as source:
                    duplicate = source.fileno
                    message = "body_failed"
                    raise RuntimeError(message)

            with pytest.raises(RuntimeError, match="body_failed"):
                await fail()
            with pytest.raises(OSError, match="Bad file descriptor"):
                os.fstat(duplicate)
        finally:
            os.close(read)
            os.close(write)

    asyncio.run(run())


def test_sdk_receives_only_async_stdin_and_preserves_returned_streams(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from collections.abc import AsyncIterator  # noqa: PLC0415 -- SDK seam test.
    from contextlib import asynccontextmanager  # noqa: PLC0415 -- SDK seam test.

    async def run() -> None:
        module = load()
        read, write = os.pipe()
        streams = (object(), object())
        received = []

        class Input:
            def fileno(self) -> int:
                return read

        @asynccontextmanager
        async def sdk(
            *, stdin: AsyncIterator[str]
        ) -> AsyncIterator[tuple[object, object]]:
            received.append(await anext(stdin))
            yield streams

        monkeypatch.setattr(module.sys, "stdin", Input())
        monkeypatch.setattr(module, "sdk_stdio_server", sdk)
        try:
            os.write(write, b"invalid\xff\n")
            async with module.stdio_server() as actual:
                assert actual is streams
            assert received == ["invalid\ufffd\n"]
            os.fstat(read)
        finally:
            os.close(read)
            os.close(write)

    asyncio.run(run())


def test_cancelled_acquisition_retains_transport_until_handoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from collections.abc import Callable  # noqa: PLC0415 -- loop seam types.
    from typing import IO  # noqa: PLC0415 -- loop seam types.

    async def run() -> None:
        module = load()
        read, write = os.pipe()
        loop = asyncio.get_running_loop()
        original = loop.connect_read_pipe
        connected, release = asyncio.Event(), asyncio.Event()
        transports: list[asyncio.ReadTransport] = []
        descriptors: list[int] = []
        receipts: list[bool] = []

        async def delayed(
            factory: Callable[[], asyncio.Protocol], pipe: IO[bytes]
        ) -> tuple[asyncio.ReadTransport, asyncio.Protocol]:
            value = await original(factory, pipe)
            transports.append(value[0])
            descriptors.append(pipe.fileno())
            connected.set()
            await release.wait()
            return value

        monkeypatch.setattr(loop, "connect_read_pipe", delayed)

        async def acquire() -> None:
            async with module.pipe_input(read, on_closed=lambda: receipts.append(True)):
                pytest.fail("cancelled acquisition must not yield")

        task = asyncio.create_task(acquire())
        try:
            await connected.wait()
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
            assert receipts == []
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert all(transport.is_closing() for transport in transports)
            assert receipts == [True]
            for fd in descriptors:
                with pytest.raises(OSError, match="Bad file descriptor"):
                    os.fstat(fd)
            os.fstat(read)
        finally:
            release.set()
            if not task.done():
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            for transport in transports:
                transport.close()
            await asyncio.sleep(0)
            os.close(read)
            os.close(write)

    asyncio.run(run())


@pytest.mark.parametrize("outcome", ["live", "other_error"])
def test_cleanup_receipt_requires_os_fd_closed(
    monkeypatch: pytest.MonkeyPatch, outcome: str
) -> None:
    import errno  # noqa: PLC0415 -- error injection constants.

    async def run() -> None:
        module = load()
        read, write = os.pipe()
        original = os.fstat
        receipts: list[bool] = []
        captured = -1

        def fstat(fd: int) -> os.stat_result:
            if fd != captured:
                return original(fd)
            if outcome == "live":
                return original(read)
            message = "SECRET fstat failed"
            raise OSError(errno.EIO, message)

        async def close() -> None:
            nonlocal captured
            async with module.pipe_input(
                read, on_closed=lambda: receipts.append(True)
            ) as source:
                captured = source.fileno

        monkeypatch.setattr(module.os, "fstat", fstat)
        try:
            with pytest.raises(OSError, match=r"^input_cleanup_failed$") as error:
                await close()
            assert "SECRET" not in str(error.value)
            assert error.value.__suppress_context__
            assert receipts == []
            with pytest.raises(OSError, match="Bad file descriptor"):
                original(captured)
            original(read)
        finally:
            os.close(read)
            os.close(write)

    asyncio.run(run())
