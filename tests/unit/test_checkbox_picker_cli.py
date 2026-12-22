# Copyright 2026 Computer Use Agent contributors
import asyncio
import sys
import threading
from typing import Self

import pytest

from computer_use_agent import checkbox_picker_cli as cli
from computer_use_agent.checkbox_catalog_native import CatalogEntry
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


class Catalog:
    def __init__(self, native: Native) -> None:
        self.native = native
        self.remaining_seconds = 10.0
        self.taken = False
        self.closed = False

    def scan(self) -> tuple[CatalogEntry, ...]:
        return (CatalogEntry(0, enabled=True),)

    def take(self, index: int) -> Native:
        assert index == 0
        self.taken = True
        return self.native

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            if not self.taken:
                self.native.close()


class Terminal:
    def __init__(self) -> None:
        self.closed = False
        self.reply: str | None = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        self.closed = True

    def pick(self, entries: tuple[CatalogEntry, ...], remaining_seconds: float) -> int:
        assert entries == (CatalogEntry(0, enabled=True),)
        return 0

    def exchange(
        self,
        preview: ReviewPreview,
        remaining_seconds: float,
        *,
        require_empty: bool = False,
    ) -> str:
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

    monkeypatch.setattr(
        cli, "_catalog", lambda pid, index: Catalog(create(pid, index, ()))
    )
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    asyncio.run(cli.launch(42, 0))
    assert creations == [(42, 0, ())]
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


def test_decline_never_serves(monkeypatch: pytest.MonkeyPatch) -> None:
    native, terminal = Native(), Terminal()
    terminal.reply = "NO"

    async def serve(_session: Session) -> None:
        pytest.fail("MCP started without confirmation")

    monkeypatch.setattr(cli, "_catalog", lambda *_args: Catalog(native))
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    with pytest.raises(ReviewError):
        asyncio.run(cli.launch(42, 0))
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


def test_no_terminal_prevents_native(monkeypatch: pytest.MonkeyPatch) -> None:
    def terminal() -> Terminal:
        message = "PRIVATE_TTY_PATH"
        raise OSError(message)

    def native(*_args: object) -> Native:
        pytest.fail("Native I/O before terminal")

    monkeypatch.setattr(cli, "_terminal", terminal)
    monkeypatch.setattr(cli, "_catalog", native)
    with pytest.raises(OSError, match="PRIVATE_TTY_PATH"):
        asyncio.run(cli.launch(42, 0))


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
        pending = asyncio.create_task(cli.launch(42, 0))
        assert await asyncio.to_thread(entered.wait, 3)
        pending.cancel()
        await asyncio.sleep(0)
        pending.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending

    monkeypatch.setattr(cli, "_catalog", lambda *_args: Catalog(native))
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
        def exchange(
            self,
            preview: ReviewPreview,
            remaining_seconds: float,
            *,
            require_empty: bool = False,
        ) -> str:
            entered.set()
            assert release.wait(3)
            return super().exchange(
                preview, remaining_seconds, require_empty=require_empty
            )

    terminal = Delayed()

    async def serve(_session: Session) -> None:
        pytest.fail("MCP started after cancellation")

    async def run() -> None:
        pending = asyncio.create_task(cli.launch(42, 0))
        assert await asyncio.to_thread(entered.wait, 3)
        pending.cancel()
        await asyncio.sleep(0)
        pending.cancel()
        assert not pending.done()
        assert not terminal.closed
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending

    monkeypatch.setattr(cli, "_catalog", lambda *_args: Catalog(native))
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    asyncio.run(run())
    assert native.closes == 1
    assert not native.writes
    assert terminal.closed


@pytest.mark.parametrize("stage", ["scan", "take", "preview", "confirm", "cleanup"])
def test_repeated_cancel_at_each_ownership_handoff(
    stage: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, release = threading.Event(), threading.Event()
    native, terminal = Native(), Terminal()
    catalog = Catalog(native)

    def block() -> None:
        entered.set()
        assert release.wait(5)

    if stage in {"scan", "take"}:
        original = getattr(catalog, stage)

        def operation(*args: object) -> object:
            value = original(*args)
            block()
            return value

        monkeypatch.setattr(catalog, stage, operation)
    elif stage == "cleanup":
        close = native.close

        def cleanup() -> None:
            block()
            close()

        monkeypatch.setattr(native, "close", cleanup)
    else:
        original_review = getattr(CheckboxReview, stage)

        def review_operation(self: CheckboxReview, *args: object) -> object:
            value = original_review(self, *args)
            block()
            return value

        monkeypatch.setattr(CheckboxReview, stage, review_operation)

    async def serve(_session: Session) -> None:
        assert stage == "cleanup"

    async def run() -> None:
        pending = asyncio.create_task(cli.launch(42, 0))
        assert await asyncio.to_thread(entered.wait, 5)
        pending.cancel()
        await asyncio.sleep(0)
        pending.cancel()
        assert not pending.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await pending

    monkeypatch.setattr(cli, "_catalog", lambda *_args: catalog)
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    try:
        asyncio.run(run())
    finally:
        release.set()
    assert native.closes == 1
    assert catalog.closed
    assert terminal.closed
    assert native.writes == 0


def test_failed_native_cleanup_does_not_skip_catalog_or_fd(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native, terminal = Native(), Terminal()
    catalog = Catalog(native)

    def close() -> None:
        native.closes += 1
        message = "SECRET cleanup"
        raise RuntimeError(message)

    async def serve(_session: Session) -> None:
        pass

    monkeypatch.setattr(native, "close", close)
    monkeypatch.setattr(cli, "_catalog", lambda *_args: catalog)
    monkeypatch.setattr(cli, "_terminal", lambda: terminal)
    monkeypatch.setattr(cli, "serve", serve)
    with pytest.raises(RuntimeError, match="SECRET cleanup"):
        asyncio.run(cli.launch(42, 0))
    assert native.closes == 1
    assert catalog.closed
    assert terminal.closed


@pytest.mark.parametrize(
    "extra", [[], ["--checkbox-path", "0"], ["--pick", "0"], ["--confirm", "yes"]]
)
def test_main_rejects_missing_consent_or_extra_selection(
    extra: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    arguments = ["picker", "--pid", "42", "--window-index", "0"]
    if extra:
        arguments.append("--allow-checkbox-catalog")
    monkeypatch.setattr(sys, "argv", [*arguments, *extra])
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 2  # noqa: PLR2004 -- argparse usage-error status.
    assert capsys.readouterr().err == "invalid_local_arguments\n"


def test_main_sanitizes_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def launch(_pid: int, _index: int) -> None:
        message = "SECRET native path"
        raise OSError(message)

    monkeypatch.setattr(cli, "launch", launch)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(
        sys,
        "argv",
        ["picker", "--pid", "42", "--window-index", "0", "--allow-checkbox-catalog"],
    )
    with pytest.raises(SystemExit) as stopped:
        cli.main()
    assert stopped.value.code == 1
    assert capsys.readouterr().err == "picker_unavailable\n"
