# Copyright 2026 Computer Use Agent contributors
import asyncio
import threading

import pytest

from computer_use_agent.window_contracts import NativeNode, NativeTree, WindowReadError
from computer_use_agent.window_session import WindowSession


class Reader:
    def __init__(self) -> None:
        self.closed = False
        self.reads = 0

    def read(self) -> NativeTree:
        self.reads += 1
        return NativeTree(
            (
                NativeNode("window", None, 0, None),
                NativeNode("button", 0, 0, enabled=True),
            ),
            truncated=False,
        )

    def close(self) -> None:
        self.closed = True


def test_freshness_and_closed() -> None:
    async def run() -> None:
        now = [0.0]
        reader = Reader()
        session = WindowSession(reader, clock=lambda: now[0])
        first = await session.observe()
        assert session.current_snapshot is not None
        now[0] = 10.0
        assert session.current_snapshot is None
        second = await session.observe()
        assert first["snapshot_id"] != second["snapshot_id"]
        await session.close()
        assert reader.closed
        with pytest.raises(WindowReadError, match="closed"):
            await session.observe()

    asyncio.run(run())


def test_cancel_busy_and_close() -> None:
    entered, release = threading.Event(), threading.Event()

    class Delayed(Reader):
        def read(self) -> NativeTree:
            entered.set()
            if not release.wait(3):
                raise OSError
            return super().read()

    async def run() -> None:
        reader = Delayed()
        session = WindowSession(reader)
        pending = asyncio.create_task(session.observe())
        assert await asyncio.to_thread(entered.wait, 3)
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        with pytest.raises(WindowReadError, match="busy"):
            await session.observe()
        closing = asyncio.create_task(session.close())
        await asyncio.sleep(0)
        closing.cancel()
        await asyncio.sleep(0)
        closing.cancel()
        assert not reader.closed
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await closing
        assert reader.closed
        assert session.current_snapshot is None
        assert reader.reads == 1

    asyncio.run(run())


@pytest.mark.parametrize("value", [1, "true", 1.0])
def test_strict_enabled(value: object) -> None:
    with pytest.raises(ValueError, match="Invalid window contract"):
        NativeNode("button", 0, 0, value)  # type: ignore[arg-type]


def test_reject_invalid_tree() -> None:
    with pytest.raises(ValueError, match="Invalid window contract"):
        NativeTree(
            (
                NativeNode("window", None, 0, None),
                NativeNode("button", 2, 0, enabled=True),
            ),
            truncated=False,
        )
    with pytest.raises(ValueError, match="Invalid window contract"):
        WindowReadError("SECRET")


@pytest.mark.parametrize(
    "reason", ["denied", "target_changed", "unsupported", "budget"]
)
def test_native_error_invalidates_snapshot(reason: str) -> None:
    class Failed(Reader):
        def read(self) -> NativeTree:
            raise WindowReadError(reason)

    async def run() -> None:
        session = WindowSession(Failed())
        with pytest.raises(WindowReadError, match=reason):
            await session.observe()
        assert session.current_snapshot is None
        await session.close()

    asyncio.run(run())


def test_timeout_and_unexpected_error(monkeypatch: pytest.MonkeyPatch) -> None:
    class Failed(Reader):
        def read(self) -> NativeTree:
            message = "SECRET"
            raise RuntimeError(message)

    async def run() -> None:
        session = WindowSession(Failed())
        with pytest.raises(WindowReadError, match="internal_error") as error:
            await session.observe()
        assert "SECRET" not in str(error.value)
        await session.close()
        monkeypatch.setattr("computer_use_agent.window_session._DEADLINE", 0)
        session = WindowSession(Reader())
        with pytest.raises(WindowReadError, match="timeout"):
            await session.observe()
        assert session.current_snapshot is None
        await session.close()

    asyncio.run(run())
