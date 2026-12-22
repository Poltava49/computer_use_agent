# Copyright 2026 Computer Use Agent contributors
"""Private PTY and FFI seams for the production picker launcher."""

import asyncio
import errno
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

from catalog_ffi import FakeAPI

import computer_use_agent.checkbox_picker_cli as cli
from computer_use_agent.checkbox_catalog_native import (
    CatalogEntry,
    CheckboxCatalogNative,
)
from computer_use_agent.checkbox_review_cli import Terminal
from computer_use_agent.execution import Session
from computer_use_agent.macos import _worker
from computer_use_agent.mcp_stdio import serve as original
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


async def run() -> None:
    tty_path, counter, mode, pid, mutation = sys.argv[1:]
    path = Path(counter)
    api = FakeAPI() if mode == "fake" else None
    descriptors: list[int] = []
    if mode not in {"fake", "real"}:
        raise ValueError

    def terminal() -> Terminal:
        fd = os.open(tty_path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
        descriptors.append(fd)
        return Terminal(fd)

    def catalog(pid: int, index: int) -> Catalog:
        return Catalog(pid, index, path, mutation, api)

    async def serve(session: Session) -> None:
        if api is not None:
            assert api.selected_writes == api.sibling_writes == 0
        await _worker(path.with_suffix(".served").touch)
        await original(session)

    try:
        with (
            patch.object(cli, "_terminal", terminal),
            patch.object(cli, "_catalog", catalog),
            patch.object(cli, "serve", serve),
        ):
            await cli.launch(int(pid), 0)
    finally:

        def record() -> None:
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

        await _worker(record)


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception:  # noqa: BLE001 -- never expose raw UI data or private paths.
        sys.stderr.write("picker_stand_failed\n")
        sys.exit(1)
