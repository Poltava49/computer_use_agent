# Copyright 2026 Computer Use Agent contributors
"""An active older observation cannot publish after a concurrent busy request."""

import asyncio
import threading

import pytest

from computer_use_agent.window_contracts import NativeNode, NativeTree, WindowReadError
from computer_use_agent.window_session import WindowSession


def test_active_generation_invalidated_without_cancelling_first_observe() -> None:
    entered, release = threading.Event(), threading.Event()
    watchdog = 3.0
    expected_reads = 2

    class Reader:
        def __init__(self) -> None:
            self.reads = 0
            self.closed = False

        def read(self) -> NativeTree:
            self.reads += 1
            entered.set()
            if not release.wait(watchdog):
                raise TimeoutError
            return NativeTree((NativeNode("window", None, 0, None),), truncated=False)

        def close(self) -> None:
            self.closed = True

    async def run() -> None:
        reader = Reader()
        session = WindowSession(reader)
        first = asyncio.create_task(session.observe())
        try:
            assert await asyncio.to_thread(entered.wait, watchdog)
            with pytest.raises(WindowReadError, match="busy"):
                await session.observe()
            assert not first.done()
            assert session.current_snapshot is None
            release.set()
            with pytest.raises(WindowReadError, match="busy"):
                await first
            assert session.current_snapshot is None
            current = await session.observe()
            cached = session.current_snapshot
            assert cached is not None
            assert current["snapshot_id"] == cached.snapshot_id
            assert reader.reads == expected_reads
        finally:
            release.set()
            await asyncio.gather(first, return_exceptions=True)
            await session.close()
        assert reader.closed

    asyncio.run(run())
