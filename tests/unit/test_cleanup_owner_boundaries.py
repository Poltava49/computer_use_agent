# Copyright 2026 Computer Use Agent contributors
"""Exercise all six actual owner finally boundaries with owned synthetic resources."""

import asyncio
import importlib
import signal
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Self
from unittest.mock import patch

import pytest

from computer_use_agent import lifecycle
from computer_use_agent.checkbox_catalog_native import CatalogEntry
from computer_use_agent.checkbox_review import ReviewPreview
from computer_use_agent.window_picker_contracts import PickerEntry

if TYPE_CHECKING:
    from collections.abc import Callable


_ORDERS = {
    "macos_cli": ["child", "native"],
    "window_cli": ["native"],
    "selected_checkbox_cli": ["native"],
    "checkbox_review_cli": ["native", "tty"],
    "checkbox_picker_cli": ["native", "catalog", "tty"],
    "window_picker_cli": ["native", "catalog", "tty"],
}


class Stand:
    """Only synthetic capabilities; no desktop or model reads are allowed."""

    remaining_seconds = 3.0
    pid = 123

    def __init__(self, fail: str) -> None:
        self.fail = fail
        self.events: list[str] = []
        self.error = RuntimeError("synthetic-close-failure")

    def event(self, name: str) -> None:
        self.events.append(name)
        if name == self.fail:
            raise self.error

    def close(self) -> None:
        self.event("native")

    def trusted(self) -> bool:
        return True

    def matches(self) -> bool:
        return True

    def read_value(self) -> bool:
        return False

    def settable(self) -> bool:
        return True

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> None:
        self.event("tty")

    def exchange(self, preview: ReviewPreview, *_args: object, **_kw: object) -> str:
        return "CONFIRM " + preview.challenge

    def pick(self, *_args: object) -> int:
        return 0

    pick_app = pick
    pick_window = pick

    def confirm(self, *_args: object) -> None:
        return None

    def poll(self) -> None:
        return None


class Catalog:
    remaining_seconds = 3.0

    def __init__(self, stand: Stand) -> None:
        self.stand = stand

    def scan(self) -> tuple[CatalogEntry, ...]:
        return (CatalogEntry(0, enabled=True),)

    def scan_apps(self) -> tuple[PickerEntry, ...]:
        return (PickerEntry(0, "synthetic app"),)

    def select_app(self, _index: int) -> tuple[PickerEntry, ...]:
        return (PickerEntry(0, "synthetic window"),)

    def take(self, _index: int) -> Stand:
        return self.stand

    def close(self) -> None:
        self.stand.event("catalog")


@pytest.mark.parametrize("kind", list(_ORDERS))
@pytest.mark.parametrize("failure", ["none", "first", "last"])
def test_actual_owner_first_last_failure_and_order(  # noqa: C901, PLR0915 -- one table preserves the same terminal oracle for six actual owners.
    tmp_path: Path, kind: str, failure: str
) -> None:
    order = _ORDERS[kind]
    failing = "" if failure == "none" else order[0 if failure == "first" else -1]
    stand = Stand(failing)

    async def run() -> None:
        cli = importlib.import_module("computer_use_agent." + kind)
        loop = asyncio.get_running_loop()
        callbacks: list[Callable[[], None]] = []
        ready = asyncio.Event()
        state = tmp_path / "state"

        async def serve(_session: object) -> None:
            ready.set()
            await asyncio.Event().wait()

        def spawn(*_args: object, **_kw: object) -> Stand:
            if kind == "macos_cli":
                state.touch(exist_ok=True)
            return stand

        with (
            patch.object(cli, "serve", side_effect=serve),
            patch.object(cli.sys, "platform", "darwin"),
            patch.object(
                loop,
                "add_signal_handler",
                side_effect=lambda _sig, cb: callbacks.append(cb),
            ),
            patch.object(loop, "remove_signal_handler", return_value=True),
            patch.object(signal, "signal"),
        ):
            if kind == "macos_cli":
                native = importlib.import_module("computer_use_agent.macos_native")
                patches = [
                    patch.object(cli.subprocess, "Popen", side_effect=spawn),
                    patch.object(
                        cli, "_stop", side_effect=lambda _child: stand.event("child")
                    ),
                    patch.object(native, "NativeBridge", side_effect=spawn),
                ]
                operation = cli.launch(tmp_path / "unused-owned-app", state)
            elif kind in {"window_cli", "selected_checkbox_cli"}:
                module = (
                    "window_native"
                    if kind == "window_cli"
                    else "selected_checkbox_native"
                )
                attribute = (
                    "NativeWindowReader"
                    if kind == "window_cli"
                    else "SelectedCheckboxNative"
                )
                native = importlib.import_module("computer_use_agent." + module)
                patches = [patch.object(native, attribute, side_effect=spawn)]
                operation = (
                    cli.launch(123, 0)
                    if kind == "window_cli"
                    else cli.launch(123, 0, (0,))
                )
            else:
                patches = [patch.object(cli, "_terminal", return_value=stand)]
                if kind == "checkbox_review_cli":
                    patches.append(patch.object(cli, "_native", side_effect=spawn))
                    operation = cli.launch(123, 0, (0,))
                else:
                    patches.append(
                        patch.object(cli, "_catalog", return_value=Catalog(stand))
                    )
                    operation = (
                        cli.launch()
                        if kind == "window_picker_cli"
                        else cli.launch(123, 0)
                    )
            with ExitStack() as stack:
                for seam in patches:
                    stack.enter_context(seam)
                supervisor = asyncio.create_task(lifecycle.supervise(operation))
                try:
                    await ready.wait()
                    callbacks[0]()
                    result = (await asyncio.gather(supervisor, return_exceptions=True))[
                        0
                    ]
                finally:
                    if not supervisor.done():
                        supervisor.cancel()
                        await asyncio.gather(supervisor, return_exceptions=True)
        assert stand.events == order
        if failure == "none":
            assert isinstance(result, lifecycle.ShutdownError)
        else:
            assert isinstance(result, Exception)
            assert not isinstance(result, lifecycle.ShutdownError)

    asyncio.run(asyncio.wait_for(run(), timeout=8))
