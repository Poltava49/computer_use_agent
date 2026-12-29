# Copyright 2026 Computer Use Agent contributors
"""Temporary directory ownership remains part of actual launcher cleanup."""

import asyncio
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from computer_use_agent import lifecycle, macos_cli, macos_native

if TYPE_CHECKING:
    from collections.abc import Callable


def test_actual_launch_tempdir_failure_preserves_error(
    tmp_path: Path,
) -> None:
    async def run() -> None:
        state = tmp_path / "state"
        events: list[str] = []
        callbacks: list[Callable[[], None]] = []
        entered = asyncio.Event()
        failure = OSError()
        loop = asyncio.get_running_loop()

        class Temporary:
            name = str(tmp_path)

            def cleanup(self) -> None:
                events.append("temporary")
                raise failure

        class Child:
            pid = 123

            def __init__(self, *_args: object, **_kwargs: object) -> None:
                state.touch()

            def poll(self) -> None:
                return None

            def terminate(self) -> None:
                events.append("child")

            def wait(self, *, timeout: float) -> int:
                events.append("wait")
                return 0

        class Bridge:
            def close(self) -> None:
                events.append("bridge")

        async def serve(_session: object) -> None:
            entered.set()
            await asyncio.Event().wait()

        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(tempfile, "TemporaryDirectory", return_value=Temporary()),
            patch.object(subprocess, "Popen", Child),
            patch.object(macos_native, "NativeBridge", return_value=Bridge()),
            patch.object(macos_cli, "serve", side_effect=serve),
            patch.object(
                loop,
                "add_signal_handler",
                side_effect=lambda _sig, callback: callbacks.append(callback),
            ),
            patch.object(loop, "remove_signal_handler", return_value=True),
            patch.object(signal, "signal"),
        ):
            supervisor = asyncio.create_task(
                lifecycle.supervise(macos_cli.launch(tmp_path / "owned-app", state))
            )
            try:
                await entered.wait()
                callbacks[0]()
                with pytest.raises(OSError) as caught:  # noqa: PT011 -- compare exact error identity, never its text.
                    await supervisor
                assert caught.value is failure
                assert events == ["child", "wait", "bridge", "temporary"]
            finally:
                if not supervisor.done():
                    supervisor.cancel()
                    await asyncio.gather(supervisor, return_exceptions=True)

    asyncio.run(asyncio.wait_for(run(), timeout=5))
