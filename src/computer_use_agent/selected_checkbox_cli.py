# Copyright 2026 Computer Use Agent contributors
"""Explicit local selection of an existing checkbox without changing its process."""

import argparse
import asyncio
import sys
from typing import Never

from computer_use_agent.execution import Session
from computer_use_agent.lifecycle import ShutdownError, cleanup_scope, supervise
from computer_use_agent.macos import _worker
from computer_use_agent.selected_checkbox import (
    SelectedCheckboxSelection,
    SelectedCheckboxSession,
)

_MAX_INDEX = 63
_MAX_PID = 2147483647
_MAX_CHILD = 15
_MAX_DEPTH = 4


async def serve(session: Session) -> None:
    """Load the SDK only after local selection and confirmation."""
    from computer_use_agent import mcp_stdio  # noqa: PLC0415 -- delay SDK.

    await mcp_stdio.serve(session)


def _pid(value: str) -> int:
    parsed = int(value)
    if not 1 <= parsed <= _MAX_PID:
        message = "invalid_selection"
        raise argparse.ArgumentTypeError(message)
    return parsed


def _index(value: str) -> int:
    parsed = int(value)
    if not 0 <= parsed <= _MAX_INDEX:
        message = "invalid_selection"
        raise argparse.ArgumentTypeError(message)
    return parsed


def _path(value: str) -> tuple[int, ...]:
    parts = value.split("/")
    if not 1 <= len(parts) <= _MAX_DEPTH or any(
        not part.isascii() or not part.isdecimal() for part in parts
    ):
        message = "invalid_selection"
        raise argparse.ArgumentTypeError(message)
    indices = tuple(int(part) for part in parts)
    if any(not 0 <= index <= _MAX_CHILD for index in indices):
        message = "invalid_selection"
        raise argparse.ArgumentTypeError(message)
    return indices


async def launch(pid: int, index: int, path: tuple[int, ...]) -> None:
    """Retain initialization and cleanup without taking ownership of the app."""
    if sys.platform != "darwin":
        raise OSError
    from computer_use_agent.selected_checkbox_native import SelectedCheckboxNative  # noqa: PLC0415 -- native imports require platform/consent gates.

    readers: list[SelectedCheckboxNative] = []
    session: SelectedCheckboxSession | None = None
    try:

        def initialize() -> None:
            readers.append(SelectedCheckboxNative(pid, index, path, consent=True))

        await _worker(initialize)
        selection = SelectedCheckboxSelection(readers[0], consent=True)
        session = SelectedCheckboxSession(selection)
        await serve(session.session)
    finally:
        with cleanup_scope():
            if session is not None:
                await session.close()
            elif readers:
                await _worker(readers[0].close)


class _Arguments(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "invalid_local_arguments\n")


def main() -> None:
    """Require local process, window and consent before accessing native APIs."""
    parser = _Arguments(description="Locally selected checkbox MCP session")
    parser.add_argument("--pid", type=_pid, required=True)
    parser.add_argument("--window-index", type=_index, required=True)
    parser.add_argument("--checkbox-path", type=_path, required=True)
    parser.add_argument("--allow-checkbox-write", action="store_true", required=True)
    arguments = parser.parse_args()
    try:
        asyncio.run(
            supervise(
                launch(arguments.pid, arguments.window_index, arguments.checkbox_path)
            )
        )
    except ShutdownError:
        parser.exit(143, "session_cancelled\n")
    except KeyboardInterrupt:
        parser.exit(130, "checkbox_session_cancelled\n")
    except Exception:  # noqa: BLE001 -- never reveal process, path or native diagnostics.
        parser.exit(1, "checkbox_session_unavailable\n")


if __name__ == "__main__":
    main()
