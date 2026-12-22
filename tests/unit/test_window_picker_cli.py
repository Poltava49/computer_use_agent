# Copyright 2026 Computer Use Agent contributors
"""Local selection must precede every read-only MCP session."""

import asyncio
import json
import threading
from typing import Self

import pytest

from computer_use_agent import window_picker_cli as cli
from computer_use_agent.checkbox_review import ReviewError
from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_picker_contracts import PickerEntry


def test_local_commands_are_strict_and_labels_escaped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[bytes] = []
    replies = iter(["APP 0", "WINDOW 1"])

    def ask(
        _self: object, prompt: bytes, _remaining: float, *, require_empty: bool
    ) -> str:
        assert require_empty
        assert prompt.isascii()
        seen.append(prompt)
        return next(replies)

    monkeypatch.setattr(cli.WindowTerminal, "_ask", ask)
    terminal = cli.WindowTerminal(-1)
    entries = (PickerEntry(0, "SECRET\x1b[2J\n\u202e"), PickerEntry(1, "same"))
    assert terminal.pick_app(entries, 2.0) == 0
    assert terminal.pick_window(entries, 2.0) == 1
    assert b"\x1b" not in b"".join(seen)
    assert b"\\u001b" in seen[0]
    assert b"\\u202e" in seen[0]


@pytest.mark.parametrize(
    "reply",
    [
        "APP 00",
        "APP -1",
        "APP +0",
        "APP 32",
        "APP \u0660",
        "APP 0 ",
        "APP 0\n",
        "WINDOW 0",
    ],
)
def test_invalid_local_choice_rejected(
    monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    monkeypatch.setattr(cli.WindowTerminal, "_ask", lambda *_a, **_kw: reply)
    with pytest.raises(ReviewError):
        cli.WindowTerminal(-1).pick_app((PickerEntry(0, "app"),), 1.0)


def test_confirmation_uses_fresh_challenge(monkeypatch: pytest.MonkeyPatch) -> None:
    challenges: list[str] = []

    def ask(
        _self: object, prompt: bytes, _remaining: float, *, require_empty: bool
    ) -> str:
        value = json.loads(prompt.split(b"\n", 1)[0])
        challenge = str(value["challenge"])
        challenges.append(challenge)
        assert value["label"] == "window"
        assert require_empty
        return "CONFIRM " + challenge

    monkeypatch.setattr(cli.WindowTerminal, "_ask", ask)
    terminal = cli.WindowTerminal(-1)
    terminal.confirm(PickerEntry(0, "window"), 2.0)
    terminal.confirm(PickerEntry(0, "window"), 2.0)
    assert len(set(challenges)) == len(challenges)


_ARGUMENT_ERROR = 2


class Harness:
    def __init__(self, *, failure: str = "", gate: str = "") -> None:
        self.events: list[str] = []
        self.failure, self.gate = failure, gate
        self.ready, self.release = threading.Event(), threading.Event()
        self.remaining_seconds = 3.0

    def event(self, value: str) -> None:
        self.events.append(value)
        if value == self.gate:
            self.ready.set()
            if not self.release.wait(5):
                raise TimeoutError
        if value == self.failure:
            raise OSError(value)

    def read(self) -> object:
        pytest.fail("must not read before MCP")

    def close(self) -> None:
        self.event("reader_close")

    def scan_apps(self) -> tuple[PickerEntry, ...]:
        self.event("apps")
        return (PickerEntry(0, "app"),)

    def select_app(self, index: int) -> tuple[PickerEntry, ...]:
        assert index == 0
        self.event("windows")
        return (PickerEntry(0, "window"),)

    def take(self, index: int) -> "Harness":
        assert index == 0
        self.event("take")
        return self

    def __enter__(self) -> Self:
        self.event("tty_open")
        return self

    def __exit__(self, *_args: object) -> None:
        self.event("tty_close")

    def pick_app(self, _entries: object, _remaining: float) -> int:
        self.event("app_pick")
        return 0

    def pick_window(self, _entries: object, _remaining: float) -> int:
        self.event("window_pick")
        return 0

    def confirm(self, _entry: object, _remaining: float) -> None:
        self.event("confirm")

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        owner = self

        class Catalog:
            remaining_seconds = 3.0
            scan_apps = owner.scan_apps
            select_app = owner.select_app
            take = owner.take

            def close(self) -> None:
                owner.event("catalog_close")

        def catalog() -> Catalog:
            owner.event("catalog_open")
            return Catalog()

        async def serve(_session: object) -> None:
            owner.event("serve")

        monkeypatch.setattr(cli, "_terminal", lambda: owner)
        monkeypatch.setattr(cli, "_catalog", catalog)
        monkeypatch.setattr(cli, "serve", serve)


@pytest.mark.parametrize("stage", ["apps", "windows", "confirm", "take", "serve"])
def test_retained_launch_order_and_cleanup(
    monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    owner = Harness(failure=stage)
    owner.install(monkeypatch)
    with pytest.raises(OSError, match=stage):
        asyncio.run(cli.launch())
    events = owner.events
    assert events[0:2] == ["tty_open", "catalog_open"]
    assert events[-2:] == ["catalog_close", "tty_close"]
    if stage == "serve":
        assert events[-3] == "reader_close"
        assert events.index("confirm") < events.index("take") < events.index("serve")
    else:
        assert "serve" not in events


@pytest.mark.parametrize(
    "stage", ["apps", "windows", "confirm", "take", "catalog_close"]
)
def test_repeated_cancel_retains_every_transfer(
    monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    owner = Harness(gate=stage)
    owner.install(monkeypatch)

    async def run() -> None:
        task = asyncio.create_task(cli.launch())
        try:
            assert await asyncio.to_thread(owner.ready.wait, 5)
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
            owner.release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            owner.release.set()
            if not task.done():
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

    asyncio.run(run())
    assert owner.events[-1] == "tty_close"
    assert "catalog_close" in owner.events
    if stage in {"take", "catalog_close"}:
        assert owner.events.count("reader_close") == 1
    if stage != "catalog_close":
        assert "serve" not in owner.events


def test_cli_rejects_external_selectors_before_native(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        "sys.argv", ["picker", "--allow-local-window-picker", "--pid", "42"]
    )
    monkeypatch.setattr(cli, "_catalog", lambda: pytest.fail("native must not start"))
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == _ARGUMENT_ERROR
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "invalid_local_arguments\n"


@pytest.mark.parametrize("stage", ["reader_close", "catalog_close"])
def test_cleanup_error_does_not_skip_other_owners(
    monkeypatch: pytest.MonkeyPatch, stage: str
) -> None:
    owner = Harness(failure=stage)
    owner.install(monkeypatch)
    error_type = WindowReadError if stage == "reader_close" else OSError
    reason = "internal_error" if stage == "reader_close" else stage
    with pytest.raises(error_type, match=reason):
        asyncio.run(cli.launch())
    assert owner.events[-1] == "tty_close"
    assert "reader_close" in owner.events
    assert "catalog_close" in owner.events


def test_no_tty_prevents_native_io(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable() -> cli.WindowTerminal:
        raise OSError

    monkeypatch.setattr(cli, "_terminal", unavailable)
    monkeypatch.setattr(cli, "_catalog", lambda: pytest.fail("must not touch native"))
    with pytest.raises(OSError, match=r"^$"):
        asyncio.run(cli.launch())
