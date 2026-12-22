# Copyright 2026 Computer Use Agent contributors
import asyncio
import threading
from collections.abc import Iterator
from typing import Self

import pytest

from computer_use_agent import checkbox_review_cli as cli
from computer_use_agent.checkbox_review import ReviewError, ReviewPreview
from computer_use_agent.execution import Session


class Native:
    def __init__(self) -> None:
        self.closes = 0
        self.writes = 0

    def trusted(self) -> bool:
        return True

    def matches(self) -> bool:
        return True

    def read_value(self) -> bool:
        return False

    def settable(self) -> bool:
        return True

    def set_value(self, *, desired: bool) -> None:
        self.writes += 1

    def close(self) -> None:
        self.closes += 1


class Terminal:
    def __init__(self) -> None:
        self.closed = False
        self.reply: str | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        self.closed = True

    def exchange(self, preview: ReviewPreview, remaining_seconds: float) -> str:
        assert 0 < remaining_seconds <= 10
        assert not self.closed
        return self.reply if self.reply is not None else f"CONFIRM {preview.challenge}"


def test_same_native_one_confirmation_before_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    native, terminal = Native(), Terminal()
    creations: list[tuple[int, int, tuple[int, ...]]] = []

    def create(pid: int, index: int, path: tuple[int, ...]) -> Native:
        creations.append((pid, index, path))
        return native

    async def serve(session: Session) -> None:
        assert terminal.closed is False
        assert native.closes == 0
        result = await session.observe()
        assert result["checked"] is False

    monkeypatch.setattr(cli, "_native", create)
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    asyncio.run(cli.launch(42, 0, (0, 0)))
    assert creations == [(42, 0, (0, 0))]
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


def test_decline_never_serves(monkeypatch: pytest.MonkeyPatch) -> None:
    native, terminal = Native(), Terminal()
    terminal.reply = "NO"

    async def serve(_session: Session) -> None:
        pytest.fail("MCP started without confirmation")

    monkeypatch.setattr(cli, "_native", lambda *_args: native)
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    with pytest.raises(ReviewError):
        asyncio.run(cli.launch(42, 0, (0,)))
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


def test_no_terminal_prevents_native(monkeypatch: pytest.MonkeyPatch) -> None:
    def terminal() -> cli.Terminal:
        message = "PRIVATE_TTY_PATH"
        raise OSError(message)

    def native(*_args: object) -> Native:
        pytest.fail("Native I/O before terminal")

    monkeypatch.setattr(cli, "_terminal", terminal)
    monkeypatch.setattr(cli, "_native", native)
    with pytest.raises(OSError, match="PRIVATE_TTY_PATH"):
        asyncio.run(cli.launch(42, 0, (0,)))


def test_cancellation_drains_terminal_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    entered, release = threading.Event(), threading.Event()
    native = Native()

    class Delayed(Terminal):
        def exchange(self, preview: ReviewPreview, remaining_seconds: float) -> str:
            entered.set()
            assert release.wait(3)
            return super().exchange(preview, remaining_seconds)

    terminal = Delayed()

    async def serve(_session: Session) -> None:
        pytest.fail("MCP started after cancellation")

    async def run() -> None:
        pending = asyncio.create_task(cli.launch(42, 0, (0,)))
        assert await asyncio.to_thread(entered.wait, 3)
        pending.cancel()
        await asyncio.sleep(0)
        pending.cancel()
        assert not pending.done()
        assert not terminal.closed
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending

    monkeypatch.setattr(cli, "_native", lambda *_args: native)
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    asyncio.run(run())
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


@pytest.mark.parametrize("reply", [b"", b"x" * 81, b"bad\xff\n", b"one\ntwo\n"])
def test_terminal_rejects_bad_input(reply: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli.os, "isatty", lambda _fd: True)
    monkeypatch.setattr(cli.os, "set_blocking", lambda *_args: None)
    monkeypatch.setattr(cli.os, "close", lambda _fd: None)
    monkeypatch.setattr(cli.os, "write", lambda _fd, data: len(data))
    monkeypatch.setattr(cli.os, "read", lambda *_args: reply)
    monkeypatch.setattr(cli.select, "select", lambda reads, writes, _errors, _timeout: (reads, writes, []))
    with cli.Terminal(12) as terminal, pytest.raises(ReviewError):
        terminal.exchange(ReviewPreview("00000000-0000-4000-8000-000000000001", False, True), 10)


def test_terminal_partial_read_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks: Iterator[bytes] = iter([b"CONFIRM token", b"\n"])
    monkeypatch.setattr(cli.os, "isatty", lambda _fd: True)
    monkeypatch.setattr(cli.os, "set_blocking", lambda *_args: None)
    monkeypatch.setattr(cli.os, "close", lambda _fd: None)
    monkeypatch.setattr(cli.os, "write", lambda _fd, data: len(data))
    monkeypatch.setattr(cli.os, "read", lambda *_args: next(chunks))
    monkeypatch.setattr(cli.select, "select", lambda reads, writes, _errors, _timeout: (reads, writes, []))
    preview = ReviewPreview("00000000-0000-4000-8000-000000000001", False, True)
    with cli.Terminal(12) as terminal:
        assert terminal.exchange(preview, 10) == "CONFIRM token"
        monkeypatch.setattr(cli.select, "select", lambda *_args: ([], [], []))
        with pytest.raises(ReviewError, match="expired"):
            terminal.exchange(preview, 10)
