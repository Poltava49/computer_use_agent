# Copyright 2026 Computer Use Agent contributors
"""Actual owned descriptor cleanup cannot lose a failed postcondition."""

import asyncio
import errno
import os
import signal
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from computer_use_agent import lifecycle, stdio_input

if TYPE_CHECKING:
    from collections.abc import Callable


def test_owned_pipe_failed_fd_receipt_survives_later_success(tmp_path: Path) -> None:
    async def run() -> None:
        path = tmp_path / "owned-input"
        path.write_bytes(b"owned input\n")
        fd = os.open(path, os.O_RDONLY)
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        callbacks: list[Callable[[], None]] = []
        checked: list[int] = []
        closed: list[bool] = []
        failures: list[OSError] = []
        later_success: list[bool] = []

        def failed_postcondition(duplicate: int) -> bool:
            # The fault seam changes only the reported postcondition. The actual
            # pipe has already closed its own duplicate, never the source FD.
            with pytest.raises(OSError) as caught:  # noqa: PT011 -- verify errno, never exception text.
                os.fstat(duplicate)
            assert caught.value.errno == errno.EBADF
            os.fstat(fd)
            checked.append(duplicate)
            return False

        async def operation() -> None:
            try:
                async with stdio_input.pipe_input(
                    fd, on_closed=lambda: closed.append(True)
                ):
                    entered.set()
                    await asyncio.Event().wait()
            except OSError as error:
                failures.append(error)
            finally:
                with lifecycle.cleanup_scope():
                    step = lifecycle.cleanup_step()
                    later_success.append(True)
                    step.complete()

        with (
            patch.object(stdio_input, "_descriptor_closed", failed_postcondition),
            patch.object(
                loop,
                "add_signal_handler",
                side_effect=lambda _sig, callback: callbacks.append(callback),
            ),
            patch.object(loop, "remove_signal_handler", return_value=True),
            patch.object(signal, "signal"),
        ):
            supervisor = asyncio.create_task(lifecycle.supervise(operation()))
            try:
                await entered.wait()
                callbacks[0]()
                with pytest.raises(lifecycle.CleanupError):
                    await supervisor
                assert len(checked) == 1
                assert len(failures) == 1
                assert closed == []
                assert later_success == [True]
                os.fstat(fd)
            finally:
                if not supervisor.done():
                    supervisor.cancel()
                    await asyncio.gather(supervisor, return_exceptions=True)
                os.close(fd)

    asyncio.run(asyncio.wait_for(run(), timeout=5))
