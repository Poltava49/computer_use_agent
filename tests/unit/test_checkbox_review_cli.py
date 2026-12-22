# Copyright 2026 Computer Use Agent contributors
import asyncio
import termios
import threading
from typing import Self

import pytest

from computer_use_agent import checkbox_review_cli as cli
from computer_use_agent.checkbox_review import (
    CheckboxReview,
    ReviewError,
    ReviewPreview,
)
from computer_use_agent.execution import Session
from computer_use_agent.selected_checkbox import SelectedCheckboxSelection

MAX_WAIT = 10


@pytest.fixture(autouse=True)
def fake_terminal_attributes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.termios.tcgetattr",
        lambda _fd: [0, 0, 0, 0, 0, 0, [0] * 32],
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.termios.tcsetattr", lambda *_args: None
    )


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
        assert 0 < remaining_seconds <= MAX_WAIT
        assert not self.closed
        return self.reply if self.reply is not None else f"CONFIRM {preview.challenge}"


def test_same_native_one_confirmation_before_serve(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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


def test_cancel_after_confirmation_transfer_cleans_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered, release = threading.Event(), threading.Event()
    native, terminal = Native(), Terminal()

    class Delayed(CheckboxReview):
        def confirm(self, reply: str) -> SelectedCheckboxSelection:
            selection = super().confirm(reply)
            entered.set()
            assert release.wait(3)
            return selection

    async def serve(_session: Session) -> None:
        pytest.fail("MCP started after cancellation")

    async def run() -> None:
        pending = asyncio.create_task(cli.launch(42, 0, (0,)))
        assert await asyncio.to_thread(entered.wait, 3)
        pending.cancel()
        await asyncio.sleep(0)
        pending.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending

    monkeypatch.setattr(cli, "_native", lambda *_args: native)
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "CheckboxReview", Delayed)
    monkeypatch.setattr(cli, "serve", serve)
    asyncio.run(run())
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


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
def test_terminal_rejects_bad_input(
    reply: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.isatty", lambda _fd: True
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.set_blocking", lambda *_args: None
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.close", lambda _fd: None
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.write", lambda _fd, data: len(data)
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.read", lambda *_args: reply
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.select.select",
        lambda reads, writes, _errors, _timeout: (reads, writes, []),
    )
    with cli.Terminal(12) as terminal, pytest.raises(ReviewError):
        terminal.exchange(
            ReviewPreview(
                "00000000-0000-4000-8000-000000000001", checked=False, writable=True
            ),
            10,
        )


def test_terminal_partial_read_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    chunks = iter([b"CONFIRM token", b"\n"])

    def read(*_args: object) -> bytes:
        try:
            return next(chunks)
        except StopIteration:
            raise BlockingIOError from None

    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.isatty", lambda _fd: True
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.set_blocking", lambda *_args: None
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.close", lambda _fd: None
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.write", lambda _fd, data: len(data)
    )
    monkeypatch.setattr("computer_use_agent.checkbox_review_cli.os.read", read)
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.select.select",
        lambda reads, writes, _errors, _timeout: (reads, writes, []),
    )
    preview = ReviewPreview(
        "00000000-0000-4000-8000-000000000001", checked=False, writable=True
    )
    with cli.Terminal(12) as terminal:
        assert terminal.exchange(preview, 10) == "CONFIRM token"
        monkeypatch.setattr(
            "computer_use_agent.checkbox_review_cli.select.select",
            lambda *_args: ([], [], []),
        )
        with pytest.raises(ReviewError, match="expired"):
            terminal.exchange(preview, 10)


def test_bad_tty_closes_fd_before_native(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[int] = []
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.isatty", lambda _fd: False
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.close", closed.append
    )
    with pytest.raises(ReviewError, match="unsupported"), cli.Terminal(12):
        pytest.fail("nonterminal accepted")
    assert closed == [12]


def test_main_invalid_arguments_do_not_reveal_input(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sys.argv", ["checkbox-review", "--pid", "PRIVATE_INVALID_PID"])
    with pytest.raises(SystemExit) as caught:
        cli.main()
    assert caught.value.code != 0
    captured = capsys.readouterr()
    assert not captured.out
    assert captured.err == "invalid_local_arguments\n"


def test_main_sanitizes_launcher_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def launch(*_args: object) -> None:
        message = "PRIVATE_NATIVE_PATH"
        raise OSError(message)

    monkeypatch.setattr("sys.platform", "darwin")
    monkeypatch.setattr(
        "sys.argv",
        [
            "checkbox-review",
            "--pid",
            "42",
            "--window-index",
            "0",
            "--checkbox-path",
            "0",
            "--allow-checkbox-preview",
        ],
    )
    monkeypatch.setattr(cli, "launch", launch)
    with pytest.raises(SystemExit) as caught:
        cli.main()
    assert caught.value.code != 0
    captured = capsys.readouterr()
    assert not captured.out
    assert captured.err == "checkbox_review_unavailable\n"


def test_noncanonical_mode_is_restored_on_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = [0, 0, 0, termios.ICANON | termios.ECHO, 0, 0, [0] * 32]
    applied: list[object] = []
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.termios.tcgetattr", lambda _fd: original
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.termios.tcsetattr",
        lambda _fd, _when, attributes: applied.append(attributes),
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.isatty", lambda _fd: True
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.set_blocking", lambda *_args: None
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.close", lambda _fd: None
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.write", lambda _fd, data: len(data)
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.os.read",
        lambda *_args: b"answer\nextra",
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_review_cli.select.select",
        lambda reads, writes, _errors, _timeout: (reads, writes, []),
    )
    preview = ReviewPreview(
        "00000000-0000-4000-8000-000000000001", checked=False, writable=True
    )
    with cli.Terminal(12) as terminal, pytest.raises(ReviewError, match="declined"):
        terminal.exchange(preview, 10)
    assert len(applied) == len((0, 1))
    assert applied[-1] is original
    assert applied[0] != original
