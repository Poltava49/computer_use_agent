# Copyright 2026 Computer Use Agent contributors

"""Explicit launcher for an owned Accessibility test application."""

import argparse
import asyncio
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from computer_use_agent.macos import MacSession, Selection, _worker
from computer_use_agent.mcp_stdio import serve


def _stop(child: subprocess.Popen[bytes]) -> None:
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


async def launch(executable: Path) -> None:
    """Launch only an explicitly selected owned test child and bind its lifetime."""
    from computer_use_agent.macos_native import NativeBridge  # noqa: PLC0415 -- lazy OS bridge.

    with tempfile.TemporaryDirectory(prefix="cua-test-") as directory:
        state = Path(directory) / "state.json"
        nonce = str(uuid4())
        child = subprocess.Popen(  # noqa: ASYNC220,S603 -- owned handle created synchronously to avoid cancellation before retention.
            [str(executable), "--nonce", nonce, "--state-file", str(state)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        bridge: NativeBridge | None = None
        selected: Selection | None = None
        try:
            async with asyncio.timeout(5):
                while not state.is_file():
                    if child.poll() is not None:
                        raise OSError
                    await asyncio.sleep(0.01)
            bridge = await asyncio.to_thread(NativeBridge, child.pid, nonce)
            selected = Selection(child, bridge, consent=True)
            await serve(MacSession(selected).session)
        finally:
            if selected is not None:
                selected.revoke()
            await _worker(lambda: _stop(child))
            if bridge is not None:
                retained = bridge
                selection = selected

                def close() -> None:
                    if selection is None:
                        retained.close()
                    else:
                        with selection.lock:
                            retained.close()

                await _worker(close)


def main() -> None:
    """Require local authorization before starting any native process."""
    parser = argparse.ArgumentParser(
        description="Owned macOS Accessibility test session"
    )
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--allow-test-window", action="store_true", required=True)
    arguments = parser.parse_args()
    try:
        asyncio.run(launch(arguments.test_app.resolve(strict=True)))
    except (OSError, TimeoutError):
        parser.exit(1, "test_session_unavailable\n")


if __name__ == "__main__":
    main()
