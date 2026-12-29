# Copyright 2026 Computer Use Agent contributors
"""Actual owned launch cleanup proves the supervisor late-error counterexample."""

import asyncio
import signal
import threading
from typing import TYPE_CHECKING, Self
from unittest.mock import patch

import pytest

from computer_use_agent import lifecycle
from computer_use_agent import window_picker_cli as cli
from computer_use_agent.window_picker_contracts import PickerEntry

if TYPE_CHECKING:
    from collections.abc import Callable


class Owners:
    def __init__(self, loop: asyncio.AbstractEventLoop, entered: asyncio.Event) -> None:
        self.loop = loop
        self.entered = entered
        self.release = threading.Event()
        self.closed: list[str] = []

    def read(self) -> None:
        pytest.fail("This owned stand does not read a desktop")

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.entered.set)
        if not self.release.wait(5):
            raise TimeoutError
        self.closed.append("reader")

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        self.closed.append("tty")

    def pick_app(self, _entries: object, _remaining: float) -> int:
        return 0

    def pick_window(self, _entries: object, _remaining: float) -> int:
        return 0

    def confirm(self, _entry: object, _remaining: float) -> None:
        return None


class Catalog:
    remaining_seconds = 3.0

    def __init__(self, owners: Owners) -> None:
        self.owners = owners

    def scan_apps(self) -> tuple[PickerEntry, ...]:
        return (PickerEntry(0, "synthetic app"),)

    def select_app(self, _index: int) -> tuple[PickerEntry, ...]:
        return (PickerEntry(0, "synthetic window"),)

    def take(self, _index: int) -> Owners:
        return self.owners

    def close(self) -> None:
        self.owners.closed.append("catalog")


@pytest.mark.parametrize("kind", ["error", "group"])
def test_actual_owned_launch_late_error_after_proven_cleanup(kind: str) -> None:
    async def run() -> None:
        loop = asyncio.get_running_loop()
        started, cleanup_entered = asyncio.Event(), asyncio.Event()
        owners = Owners(loop, cleanup_entered)
        callbacks: list[Callable[[], None]] = []
        received: Exception | None = None
        cancelled = 0
        before = lifecycle.stop_event()
        previous = signal.getsignal(signal.SIGTERM)
        failure: Exception = RuntimeError("synthetic late operation failure")
        if kind == "group":
            failure = ExceptionGroup("synthetic operation group", [failure])

        async def serve(_session: object) -> None:
            nonlocal cancelled
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled += 1
                raise failure from None

        with (
            patch.object(cli, "_terminal", return_value=owners),
            patch.object(cli, "_catalog", return_value=Catalog(owners)),
            patch.object(cli, "serve", side_effect=serve),
            patch.object(
                loop,
                "add_signal_handler",
                side_effect=lambda _sig, cb: callbacks.append(cb),
            ),
            patch.object(loop, "remove_signal_handler", return_value=True) as remove,
            patch.object(signal, "signal") as restore,
        ):
            supervisor = asyncio.create_task(lifecycle.supervise(cli.launch()))
            try:
                await started.wait()
                callbacks[0]()
                callbacks[0]()
                await cleanup_entered.wait()
                assert not supervisor.done()
                assert owners.closed == []
                owners.release.set()
                try:
                    await supervisor
                except Exception as error:  # noqa: BLE001 -- compare closed terminal type only after checking owner proof.
                    received = error
                # This proof runs even on baseline RED: actual launch/session/worker
                # finally closed each synthetic retained owner, in original order.
                assert owners.closed == ["reader", "catalog", "tty"]
                assert cancelled == 1
                remove.assert_called_once_with(signal.SIGTERM)
                restore.assert_called_once_with(signal.SIGTERM, previous)
                assert isinstance(received, lifecycle.ShutdownError), (
                    "missing SIGTERM priority after proven owned cleanup"
                )
                assert str(received) == ""
                assert received.__cause__ is None
                assert received.__suppress_context__ or received.__context__ is None
            finally:
                owners.release.set()
                if not supervisor.done():
                    supervisor.cancel()
                    await asyncio.gather(supervisor, return_exceptions=True)
        assert lifecycle.stop_event() is before

    asyncio.run(asyncio.wait_for(run(), timeout=8))
