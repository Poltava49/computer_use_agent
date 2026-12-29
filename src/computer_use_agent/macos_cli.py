# Copyright 2026 Computer Use Agent contributors

"""Explicit launcher for an owned Accessibility test application."""

import argparse
import asyncio

# Explicit trusted local test application launcher.
import subprocess  # nosec B404
import sys
import tempfile
from pathlib import Path
from typing import Never
from uuid import uuid4

from computer_use_agent.lifecycle import ShutdownError, cleanup_scope, supervise
from computer_use_agent.macos import MacSession, Selection, _worker
from computer_use_agent.mcp_stdio import serve


def _stop(child: subprocess.Popen[bytes]) -> None:
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)


async def launch(executable: Path, state_file: Path | None = None) -> None:
    """Launch only an explicitly selected owned test child and bind its lifetime."""
    if sys.platform != "darwin":
        raise OSError

    from computer_use_agent.macos_native import NativeBridge  # noqa: PLC0415 -- lazy OS bridge.

    temporary = tempfile.TemporaryDirectory(prefix="cua-test-")
    try:
        directory = temporary.name
        state = state_file if state_file is not None else Path(directory) / "state.json"
        if state.exists():
            raise OSError
        nonce = str(uuid4())
        # Local executable is explicitly selected; argv is fixed and shell=False.
        # Synchronous spawn retains ownership before the first cancellation point.
        child = subprocess.Popen(  # noqa: ASYNC220,S603 # nosec B603
            [str(executable), "--nonce", nonce, "--state-file", str(state)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        bridges: list[NativeBridge] = []
        selected: Selection | None = None
        try:
            async with asyncio.timeout(5):
                while not state.is_file():
                    if child.poll() is not None:
                        raise OSError
                    await asyncio.sleep(0.01)

            def initialize() -> None:
                bridges.append(NativeBridge(child.pid, nonce))

            await _worker(initialize)
            selected = Selection(child, bridges[0], consent=True)
            await serve(MacSession(selected).session)
        finally:
            with cleanup_scope():
                if selected is not None:
                    selected.revoke()

                def cleanup() -> None:
                    try:
                        _stop(child)
                    finally:
                        if bridges:
                            if selected is None:
                                bridges[0].close()
                            else:
                                with selected.lock:
                                    bridges[0].close()

                await _worker(cleanup)
    finally:
        with cleanup_scope():
            temporary.cleanup()


class _Arguments(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "invalid_local_arguments\n")


def main() -> None:
    """Require local authorization before starting any native process."""
    parser = _Arguments(description="Owned macOS Accessibility test session")
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--allow-test-window", action="store_true", required=True)
    parser.add_argument("--state-file", type=Path)
    arguments = parser.parse_args()
    try:
        asyncio.run(
            supervise(
                launch(arguments.test_app.resolve(strict=True), arguments.state_file)
            )
        )
    except ShutdownError:
        parser.exit(143, "session_cancelled\n")
    except Exception:  # noqa: BLE001 -- fail closed without private bootstrap diagnostics.
        parser.exit(1, "test_session_unavailable\n")


if __name__ == "__main__":
    main()
