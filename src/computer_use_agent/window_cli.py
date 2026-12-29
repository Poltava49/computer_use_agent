# Copyright 2026 Computer Use Agent contributors
"""Explicit local selection of an existing window without changing its process."""

import argparse
import asyncio
import sys
from typing import Never

from computer_use_agent.lifecycle import ShutdownError, cleanup_scope, supervise
from computer_use_agent.macos import _worker
from computer_use_agent.window_mcp import serve
from computer_use_agent.window_session import WindowSession

_MAX_INDEX = 63


def _pid(value: str) -> int:
    parsed = int(value)
    if parsed <= 0:
        message = "invalid_selection"
        raise argparse.ArgumentTypeError(message)
    return parsed


def _index(value: str) -> int:
    parsed = int(value)
    if not 0 <= parsed <= _MAX_INDEX:
        message = "invalid_selection"
        raise argparse.ArgumentTypeError(message)
    return parsed


async def launch(pid: int, index: int) -> None:
    """Retain initialization and cleanup without taking ownership of the app."""
    if sys.platform != "darwin":
        raise OSError
    from computer_use_agent.window_native import NativeWindowReader  # noqa: PLC0415 -- native imports require platform/consent gates.

    readers: list[NativeWindowReader] = []
    session: WindowSession | None = None
    try:

        def initialize() -> None:
            readers.append(NativeWindowReader(pid, index, consent=True))

        await _worker(initialize)
        session = WindowSession(readers[0])
        await serve(session)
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
    parser = _Arguments(description="Read-only selected-window MCP session")
    parser.add_argument("--pid", type=_pid, required=True)
    parser.add_argument("--window-index", type=_index, required=True)
    parser.add_argument("--allow-selected-window", action="store_true", required=True)
    arguments = parser.parse_args()
    try:
        asyncio.run(supervise(launch(arguments.pid, arguments.window_index)))
    except ShutdownError:
        parser.exit(143, "session_cancelled\n")
    except KeyboardInterrupt:
        parser.exit(130, "window_session_cancelled\n")
    except Exception:  # noqa: BLE001 -- never reveal process, path or native diagnostics.
        parser.exit(1, "window_session_unavailable\n")


if __name__ == "__main__":
    main()
