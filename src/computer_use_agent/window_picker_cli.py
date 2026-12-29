# Copyright 2026 Computer Use Agent contributors
"""Choose an application and exact retained window before read-only MCP."""

import asyncio
import json
import os
import sys
from typing import Protocol, cast
from uuid import uuid4

from computer_use_agent.checkbox_review import ReviewError
from computer_use_agent.checkbox_review_cli import Terminal
from computer_use_agent.lifecycle import ShutdownError, cleanup_scope, supervise
from computer_use_agent.macos import _worker
from computer_use_agent.selected_checkbox_cli import _Arguments
from computer_use_agent.window_picker_contracts import PickerEntry
from computer_use_agent.window_session import WindowReader, WindowSession

_MAX_APPS = 32
_MAX_WINDOWS = 64
_MAX_PROMPT = 32768


async def serve(session: WindowSession) -> None:
    """Load the SDK only after local selection and confirmation."""
    from computer_use_agent import window_mcp  # noqa: PLC0415 -- delay SDK.

    await window_mcp.serve(session)


def _entries(entries: tuple[PickerEntry, ...], maximum: int) -> None:
    if (
        type(entries) is not tuple
        or not 1 <= len(entries) <= maximum
        or any(
            type(entry) is not PickerEntry or entry.index != index
            for index, entry in enumerate(entries)
        )
    ):
        reason = "unsupported"
        raise ReviewError(reason)


def _index(index: int, entries: tuple[PickerEntry, ...]) -> None:
    if type(index) is not int or not 0 <= index < len(entries):
        reason = "declined"
        raise ReviewError(reason)


class WindowTerminal(Terminal):
    """Keep every untrusted label and local response on one owned terminal."""

    def _exchange(self, value: object, command: str, remaining: float) -> str:
        prompt = (
            json.dumps(value, ensure_ascii=True) + "\nReply " + command + "\n> "
        ).encode("ascii")
        if len(prompt) > _MAX_PROMPT:
            reason = "unsupported"
            raise ReviewError(reason)
        return self._ask(prompt, remaining, require_empty=True)

    def _pick(
        self, entries: tuple[PickerEntry, ...], remaining: float, *, kind: str
    ) -> int:
        _entries(entries, _MAX_APPS if kind == "APP" else _MAX_WINDOWS)
        value = [{"index": entry.index, "label": entry.label} for entry in entries]
        reply = self._exchange(value, kind + " N", remaining)
        choices = tuple(f"{kind} {entry.index}" for entry in entries)
        if reply not in choices:
            reason = "declined"
            raise ReviewError(reason)
        return choices.index(reply)

    def pick_app(self, entries: tuple[PickerEntry, ...], remaining: float) -> int:
        """Select one displayed application ordinal without choosing a PID."""
        return self._pick(entries, remaining, kind="APP")

    def pick_window(self, entries: tuple[PickerEntry, ...], remaining: float) -> int:
        """Select one displayed retained window ordinal."""
        return self._pick(entries, remaining, kind="WINDOW")

    def confirm(self, entry: PickerEntry, remaining: float) -> None:
        """Require fresh confirmation before adopting the read-only capability."""
        if type(entry) is not PickerEntry:
            reason = "unsupported"
            raise ReviewError(reason)
        challenge = str(uuid4())
        command = "CONFIRM " + challenge
        if (
            self._exchange(
                {"label": entry.label, "challenge": challenge}, command, remaining
            )
            != command
        ):
            reason = "declined"
            raise ReviewError(reason)


class Catalog(Protocol):
    """One local native selection with a finite, non-renewable lifetime."""

    @property
    def remaining_seconds(self) -> float:
        """Return the active stage lifetime without native I/O."""
        ...

    def scan_apps(self) -> tuple[PickerEntry, ...]:
        """Return a complete bounded local application list once."""
        ...

    def select_app(self, index: int) -> tuple[PickerEntry, ...]:
        """Retain the selected application's exact windows once."""
        ...

    def take(self, index: int) -> WindowReader:
        """Transfer independent ownership of one retained window."""
        ...

    def close(self) -> None:
        """Release all remaining catalog references."""
        ...


def _catalog() -> Catalog:
    from computer_use_agent.window_catalog_native import LocalWindowCatalog  # noqa: PLC0415 -- native libraries stay behind local consent and TTY.

    return LocalWindowCatalog(consent=True)


def _terminal() -> WindowTerminal:
    flags = os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC | os.O_NOFOLLOW
    return WindowTerminal(os.open("/dev/tty", flags))


async def launch() -> None:
    """Keep every transfer inside retained workers and independently close owners."""
    terminals: list[WindowTerminal] = []
    catalogs: list[Catalog] = []
    readers: list[WindowReader] = []
    session: WindowSession | None = None
    try:

        def open_terminal() -> None:
            terminal = _terminal()
            terminal.__enter__()
            terminals.append(terminal)

        await _worker(open_terminal)
        await _worker(lambda: catalogs.append(_catalog()))
        catalog, terminal = catalogs[0], terminals[0]
        apps = cast("tuple[PickerEntry, ...]", await _worker(catalog.scan_apps))
        _entries(apps, _MAX_APPS)
        app = cast(
            "int",
            await _worker(lambda: terminal.pick_app(apps, catalog.remaining_seconds)),
        )
        _index(app, apps)
        windows = cast(
            "tuple[PickerEntry, ...]", await _worker(lambda: catalog.select_app(app))
        )
        _entries(windows, _MAX_WINDOWS)
        window = cast(
            "int",
            await _worker(
                lambda: terminal.pick_window(windows, catalog.remaining_seconds)
            ),
        )
        _index(window, windows)
        await _worker(
            lambda: terminal.confirm(windows[window], catalog.remaining_seconds)
        )
        await _worker(lambda: readers.append(catalog.take(window)))
        session = WindowSession(readers[0])
        await serve(session)
    finally:
        with cleanup_scope():
            try:
                if session is not None:
                    await session.close()
                elif readers:
                    await _worker(readers[0].close)
            finally:
                try:
                    if catalogs:
                        await _worker(catalogs[0].close)
                finally:
                    if terminals:
                        await _worker(terminals[0].__exit__)


def main() -> None:
    """Require explicit local metadata consent; expose only finite diagnostics."""
    parser = _Arguments(
        description="Choose an application and window for read-only MCP"
    )
    parser.add_argument(
        "--allow-local-window-picker", action="store_true", required=True
    )
    parser.parse_args()
    if sys.platform != "darwin":
        parser.exit(1, "window_picker_unavailable\n")
    try:
        asyncio.run(supervise(launch()))
    except ShutdownError:
        parser.exit(143, "window_picker_cancelled\n")
    except KeyboardInterrupt:
        parser.exit(130, "window_picker_cancelled\n")
    except Exception:  # noqa: BLE001 -- never publish application metadata or native paths.
        parser.exit(1, "window_picker_unavailable\n")


if __name__ == "__main__":
    main()
