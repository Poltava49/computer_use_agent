# Copyright 2026 Computer Use Agent contributors
"""Cancelable pipe input for the owned picker fixture's official SDK transport."""

import asyncio
import errno
import os
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, cast

from anyio.streams.memory import MemoryObjectReceiveStream, MemoryObjectSendStream
from mcp.server.stdio import stdio_server as sdk_stdio_server
from mcp.shared.message import SessionMessage

if TYPE_CHECKING:
    import anyio


class PipeInput:
    """Iterate UTF-8 lines without executor threads or ownership of original stdin."""

    def __init__(self, reader: asyncio.StreamReader, fd: int) -> None:
        self._reader = reader
        self.fileno = fd

    def __aiter__(self) -> "PipeInput":
        return self

    async def __anext__(self) -> str:
        data = await self._reader.readline()
        if not data:
            raise StopAsyncIteration
        return data.decode("utf-8", errors="replace")


class _Protocol(asyncio.StreamReaderProtocol):
    def __init__(self, reader: asyncio.StreamReader) -> None:
        super().__init__(reader)
        self.closed: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    def connection_lost(self, exc: Exception | None) -> None:
        super().connection_lost(exc)
        if not self.closed.done():
            self.closed.set_result(None)


async def _closed(future: asyncio.Future[None]) -> bool:
    cancelled = False
    while not future.done():
        try:
            await asyncio.shield(future)
        except asyncio.CancelledError:
            cancelled = True
    future.result()
    return cancelled


def _descriptor_closed(fd: int) -> bool:
    try:
        os.fstat(fd)
    except OSError as error:
        return error.errno == errno.EBADF
    return False


@asynccontextmanager
async def pipe_input(
    fd: int, *, on_closed: Callable[[], None] | None = None
) -> AsyncIterator[PipeInput]:
    """Own one duplicate and its transport until cancellation-safe close completes."""
    duplicate = os.dup(fd)
    try:
        pipe = os.fdopen(duplicate, "rb", buffering=0)
    except BaseException:
        os.close(duplicate)
        raise
    transport: asyncio.ReadTransport | None = None
    reader = asyncio.StreamReader()
    protocol = _Protocol(reader)
    try:
        acquisition = asyncio.create_task(
            asyncio.get_running_loop().connect_read_pipe(lambda: protocol, pipe)
        )
        cancelled = False
        while not acquisition.done():
            try:
                await asyncio.shield(acquisition)
            except asyncio.CancelledError:
                cancelled = True
        transport, _ = acquisition.result()
        if cancelled:
            raise asyncio.CancelledError
        yield PipeInput(reader, duplicate)
    finally:
        cancelled = False
        if transport is not None:
            transport.close()
            cancelled = await _closed(protocol.closed)
        else:
            pipe.close()
        if not pipe.closed or not _descriptor_closed(duplicate):
            message = "input_cleanup_failed"
            raise OSError(message) from None
        if on_closed is not None:
            on_closed()
        if cancelled:
            raise asyncio.CancelledError


@asynccontextmanager
async def stdio_server(
    *, on_closed: Callable[[], None] | None = None
) -> AsyncIterator[
    tuple[
        MemoryObjectReceiveStream[SessionMessage | Exception],
        MemoryObjectSendStream[SessionMessage],
    ]
]:
    """Keep SDK framing and stdout; replace only its blocking stdin iterator."""
    # SDK's annotation is narrower than its actual async-iterator-only usage.
    async with (
        pipe_input(sys.stdin.fileno(), on_closed=on_closed) as source,
        sdk_stdio_server(stdin=cast("anyio.AsyncFile[str]", source)) as streams,
    ):
        yield streams
