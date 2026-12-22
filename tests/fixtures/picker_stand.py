# Copyright 2026 Computer Use Agent contributors
"""Private PTY and FFI seams for the production picker launcher."""

import asyncio
import errno
import json
import os
import signal
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch

from catalog_ffi import FakeAPI
from picker_input import stdio_server

import computer_use_agent.checkbox_picker_cli as cli
from computer_use_agent import mcp_stdio
from computer_use_agent.checkbox_catalog_native import (
    CatalogEntry,
    CheckboxCatalogNative,
)
from computer_use_agent.checkbox_review import CheckboxReview
from computer_use_agent.checkbox_review_cli import Terminal
from computer_use_agent.execution import Session
from computer_use_agent.macos import _worker
from computer_use_agent.mcp_stdio import serve as original
from computer_use_agent.selected_checkbox import (
    Native,
    SelectedCheckboxSelection,
    SelectedCheckboxSession,
)
from computer_use_agent.selected_checkbox_native import SelectedCheckboxNative


def verify_descriptors(descriptors: list[int]) -> None:
    for fd in descriptors:
        error_number = None
        try:
            os.fstat(fd)
        except OSError as error:
            error_number = error.errno
        assert error_number == errno.EBADF


class Catalog(CheckboxCatalogNative):
    def __init__(
        self, pid: int, index: int, path: Path, mode: str, api: FakeAPI | None
    ) -> None:
        self.path, self.mode, self.fake = path, mode, api
        super().__init__(pid, index, consent=True, api=api)

    def scan(self) -> tuple[CatalogEntry, ...]:
        entries = super().scan()
        if self.fake is not None:
            if self.mode == "reorder":
                self.fake.reorder()
            elif self.mode == "replace":
                self.fake.replace()
        return entries

    def take(self, index: int) -> SelectedCheckboxNative:
        if self.mode == "queued":
            self.path.with_suffix(".taking").touch()
            deadline = time.monotonic() + 3
            while not self.path.with_suffix(".release").exists():
                if time.monotonic() >= deadline:
                    raise TimeoutError
                time.sleep(0.01)
        return super().take(index)


def record(api: FakeAPI | None, descriptors: list[int], path: Path) -> None:
    """Publish closure only after all resource checks pass."""
    if api is not None:
        assert all(count == 0 for count in api.refs.values())
        path.write_text(
            json.dumps(
                {
                    "selected_writes": api.selected_writes,
                    "sibling_writes": api.sibling_writes,
                }
            )
        )
    verify_descriptors(descriptors)
    path.with_suffix(".closed").touch()


@contextmanager
def cleanup_receipt(
    name: str,
    receipts: dict[str, bool],
    failures: set[str],
) -> Iterator[None]:
    """Keep every failed release attempt sticky across idempotent retries."""
    receipts[name] = False
    try:
        yield
    except BaseException:
        failures.add(name)
        raise
    else:
        receipts[name] = name not in failures


async def run() -> None:
    tty_path, counter, mode, pid, mutation = sys.argv[1:]
    path = Path(counter)
    api = FakeAPI() if mode == "fake" else None
    descriptors: list[int] = []
    if mode not in {"fake", "real"}:
        raise ValueError

    receipts: dict[str, bool] = {}
    failures: set[str] = set()
    original_close = cli._close_current  # noqa: SLF001 -- fixture observes cleanup returns.

    async def close_current(
        session: SelectedCheckboxSession | None,
        selections: list[SelectedCheckboxSelection],
        reviews: list[CheckboxReview],
        natives: list[Native],
    ) -> None:
        with cleanup_receipt("owner", receipts, failures):
            await original_close(session, selections, reviews, natives)

    class OwnedTerminal(Terminal):
        def __exit__(self, *args: object) -> None:
            with cleanup_receipt("tty", receipts, failures):
                super().__exit__(*args)

    class OwnedCatalog(Catalog):
        def close(self) -> None:
            with cleanup_receipt("catalog", receipts, failures):
                super().close()

    def terminal() -> Terminal:
        fd = os.open(tty_path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
        descriptors.append(fd)
        receipts["tty"] = False
        return OwnedTerminal(fd)

    def catalog(pid: int, index: int) -> Catalog:
        receipts["catalog"] = False
        return OwnedCatalog(pid, index, path, mutation, api)

    async def serve(session: Session) -> None:
        if api is not None:
            assert api.selected_writes == api.sibling_writes == 0
        await _worker(path.with_suffix(".served").touch)
        receipts["input"] = False
        await original(session)

    try:
        with (
            patch.object(cli, "_terminal", terminal),
            patch.object(cli, "_catalog", catalog),
            patch.object(cli, "serve", serve),
            patch.object(cli, "_close_current", close_current),
            patch.object(
                mcp_stdio,
                "stdio_server",
                partial(stdio_server, on_closed=partial(receipts.update, input=True)),
            ),
        ):
            await cli.launch(int(pid), 0)
    finally:
        if receipts.get("owner") and all(receipts.values()):
            await _worker(lambda: record(api, descriptors, path))


async def supervised() -> None:
    """Convert fixture SIGTERM to one retained cancellation, then drain cleanup."""
    loop = asyncio.get_running_loop()
    owned: asyncio.Task[None] | None = None
    requested = external = False

    def cancel_once() -> None:
        nonlocal requested
        if not requested and owned is not None:
            requested = True
            owned.cancel()

    loop.add_signal_handler(signal.SIGTERM, cancel_once)
    try:
        owned = asyncio.create_task(run())
        while not owned.done():
            try:
                await asyncio.shield(owned)
            except asyncio.CancelledError:
                current = asyncio.current_task()
                external |= current is not None and current.cancelling() > 0
                cancel_once()
        try:
            owned.result()
        except asyncio.CancelledError:
            if external or not requested:
                raise
        if external:
            raise asyncio.CancelledError
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


if __name__ == "__main__":
    try:
        asyncio.run(supervised())
    except Exception:  # noqa: BLE001 -- never expose raw UI data or private paths.
        sys.stderr.write("picker_stand_failed\n")
        sys.exit(1)
