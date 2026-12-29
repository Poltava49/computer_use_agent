# Copyright 2026 Computer Use Agent contributors
"""Local controlling-terminal confirmation before exposing checkbox MCP."""

import asyncio
import json
import math
import os
import select
import sys
import termios
import time
from typing import Never, Self, cast

from computer_use_agent.checkbox_catalog_native import CatalogEntry
from computer_use_agent.checkbox_review import (
    CheckboxReview,
    ReviewError,
    ReviewPreview,
)
from computer_use_agent.lifecycle import (
    ShutdownError,
    cleanup_scope,
    stop_event,
    supervise,
)
from computer_use_agent.macos import _worker
from computer_use_agent.selected_checkbox import (
    Native,
    SelectedCheckboxSelection,
    SelectedCheckboxSession,
)
from computer_use_agent.selected_checkbox_cli import (
    _Arguments,
    _index,
    _path,
    _pid,
    serve,
)

_MAX_CANDIDATES = 8
_MAX_INPUT = 80
_MAX_WAIT = 10.0


def _failure(reason: str) -> Never:
    raise ReviewError(reason)


class Terminal:
    """Own one local terminal fd; never consume the MCP input stream."""

    def __init__(self, fd: int) -> None:
        """Take ownership; injected fds are available only to local test code."""
        self._fd = fd
        self._stop = stop_event()

    def __enter__(self) -> Self:
        """Require a terminal and enforce nonblocking operations."""
        try:
            if not os.isatty(self._fd):
                _failure("unsupported")
            os.set_blocking(self._fd, False)
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_args: object) -> None:
        """Close exactly once, including terminal setup failures."""
        if self._fd >= 0:
            fd, self._fd = self._fd, -1
            os.close(fd)

    def _wait(self, deadline: float, *, write: bool) -> None:
        while True:
            if self._stop is not None and self._stop.is_set():
                _failure("declined")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _failure("expired")
            timeout = remaining if self._stop is None else min(remaining, 0.1)
            reads, writes, _ = select.select(
                [] if write else [self._fd], [self._fd] if write else [], [], timeout
            )
            if self._stop is not None and self._stop.is_set():
                _failure("declined")
            if writes if write else reads:
                return
            if self._stop is None:
                _failure("expired")

    def _prompt(self, data: bytes, deadline: float) -> None:
        while data:
            self._wait(deadline, write=True)
            try:
                size = os.write(self._fd, data)
            except BlockingIOError:
                continue
            if size <= 0:
                _failure("declined")
            data = data[size:]

    def pick(self, entries: tuple[CatalogEntry, ...], remaining_seconds: float) -> int:
        """Choose one displayed ordinal without authorizing a write."""
        if (
            type(entries) is not tuple
            or not 1 <= len(entries) <= _MAX_CANDIDATES
            or any(
                type(entry) is not CatalogEntry or entry.index != index
                for index, entry in enumerate(entries)
            )
        ):
            _failure("unsupported")
        prompt = (
            json.dumps(
                [
                    {"index": entry.index, "role": "checkbox", "enabled": entry.enabled}
                    for entry in entries
                ]
            )
            + "\nReply PICK N\n> "
        )
        reply = self._ask(prompt.encode("ascii"), remaining_seconds, require_empty=True)
        if reply not in tuple(f"PICK {entry.index}" for entry in entries):
            _failure("declined")
        return int(reply[-1])

    def exchange(
        self,
        preview: ReviewPreview,
        remaining_seconds: float,
        *,
        require_empty: bool = False,
    ) -> str:
        """Request confirmation using the same bounded terminal framing."""
        value = {
            "role": "checkbox",
            "checked": preview.checked,
            "writable": preview.writable,
            "challenge": preview.challenge,
        }
        prompt = json.dumps(value) + f"\nReply CONFIRM {preview.challenge}\n> "
        return self._ask(
            prompt.encode("ascii"), remaining_seconds, require_empty=require_empty
        )

    def _ask(
        self, prompt: bytes, remaining_seconds: float, *, require_empty: bool
    ) -> str:
        """Restore terminal state before returning any bounded local reply."""
        if not math.isfinite(remaining_seconds) or remaining_seconds <= 0:
            _failure("expired")
        deadline = time.monotonic() + min(remaining_seconds, _MAX_WAIT)
        original = termios.tcgetattr(self._fd)
        temporary = list(original)
        temporary[6] = list(original[6])
        temporary[3] &= ~(termios.ICANON | termios.ECHO)
        temporary[6][termios.VMIN] = 1
        temporary[6][termios.VTIME] = 0
        try:
            termios.tcsetattr(self._fd, termios.TCSANOW, temporary)
            if require_empty:
                try:
                    queued = os.read(self._fd, _MAX_INPUT + 1)
                except BlockingIOError:
                    queued = b""
                if queued:
                    _failure("declined")
            reply = self._read_reply(prompt, deadline)
        finally:
            termios.tcsetattr(self._fd, termios.TCSANOW, original)
        if time.monotonic() >= deadline:
            _failure("expired")
        return reply

    def _read_reply(self, prompt: bytes, deadline: float) -> str:
        self._prompt(prompt, deadline)
        response = bytearray()
        while True:
            self._wait(deadline, write=False)
            try:
                part = os.read(self._fd, _MAX_INPUT + 1 - len(response))
            except BlockingIOError:
                continue
            if not part:
                _failure("declined")
            response.extend(part)
            if len(response) > _MAX_INPUT or not response.isascii():
                _failure("declined")
            if b"\n" in response:
                if response.count(b"\n") != 1 or response[-1:] != b"\n":
                    _failure("declined")
                # Noncanonical mode also exposes an incomplete trailing line.
                # Reject data already queued behind the first response.
                try:
                    extra = os.read(self._fd, _MAX_INPUT + 1 - len(response))
                except BlockingIOError:
                    extra = b""
                if extra:
                    _failure("declined")
                return response[:-1].decode("ascii")
            if len(response) == _MAX_INPUT:
                _failure("declined")


def _terminal() -> Terminal:
    flags = os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY | os.O_CLOEXEC | os.O_NOFOLLOW
    return Terminal(os.open("/dev/tty", flags))


def _native(pid: int, index: int, path: tuple[int, ...]) -> Native:
    if sys.platform != "darwin":
        _failure("unsupported")
    from computer_use_agent.selected_checkbox_native import SelectedCheckboxNative  # noqa: PLC0415 -- native libraries stay behind platform and TTY gates.

    return SelectedCheckboxNative(pid, index, path, consent=True)


async def launch(pid: int, index: int, path: tuple[int, ...]) -> None:
    """Retain every worker and transfer ownership only after local confirmation."""
    terminals: list[Terminal] = []
    natives: list[Native] = []
    reviews: list[CheckboxReview] = []
    selections: list[SelectedCheckboxSelection] = []
    session: SelectedCheckboxSession | None = None
    try:

        def open_terminal() -> None:
            terminal = _terminal()
            terminal.__enter__()
            terminals.append(terminal)

        await _worker(open_terminal)

        def initialize() -> None:
            natives.append(_native(pid, index, path))
            reviews.append(CheckboxReview(natives[0]))

        await _worker(initialize)
        review, terminal = reviews[0], terminals[0]
        preview = cast("ReviewPreview", await _worker(review.preview))
        reply = cast(
            "str",
            await _worker(lambda: terminal.exchange(preview, review.remaining_seconds)),
        )

        def confirm() -> None:
            # Save the transfer before a cancelled await can discard the result.
            selections.append(review.confirm(reply))

        await _worker(confirm)
        session = SelectedCheckboxSession(selections[0])
        await serve(session.session)
    finally:
        with cleanup_scope():
            try:
                if selections:
                    selections[0].revoke()
                if session is not None:
                    await session.close()
                elif selections:
                    await _worker(selections[0].close)
                elif reviews:
                    await _worker(reviews[0].close)
                elif natives:
                    await _worker(natives[0].close)
            finally:
                if terminals:
                    await _worker(terminals[0].__exit__)


def main() -> None:
    """Keep protocol streams free of prompts and private diagnostics."""
    parser = _Arguments(description="Local checkbox preview and confirmation")
    parser.add_argument("--pid", type=_pid, required=True)
    parser.add_argument("--window-index", type=_index, required=True)
    parser.add_argument("--checkbox-path", type=_path, required=True)
    parser.add_argument("--allow-checkbox-preview", action="store_true", required=True)
    arguments = parser.parse_args()
    if sys.platform != "darwin":
        parser.exit(1, "checkbox_review_unavailable\n")
    try:
        asyncio.run(
            supervise(
                launch(arguments.pid, arguments.window_index, arguments.checkbox_path)
            )
        )
    except ShutdownError:
        parser.exit(143, "session_cancelled\n")
    except KeyboardInterrupt:
        parser.exit(130, "checkbox_review_cancelled\n")
    except Exception:  # noqa: BLE001 -- never publish terminal paths or native diagnostics.
        parser.exit(1, "checkbox_review_unavailable\n")


if __name__ == "__main__":
    main()
