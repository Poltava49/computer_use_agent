# Copyright 2026 Computer Use Agent contributors

import asyncio
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from computer_use_agent import macos_cli, macos_native


@pytest.mark.parametrize("arguments", [[], ["--test-app", "/explicit/app"]])
def test_explicit_authorization_required(
    monkeypatch: pytest.MonkeyPatch, arguments: list[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["macos-test", *arguments])
    with pytest.raises(SystemExit, match="2"):
        macos_cli.main()


def test_initialization_cancellation_closes_retained_bridge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, release = threading.Event(), threading.Event()
    closed: list[bool] = []
    state = tmp_path / "state"

    class Child:
        pid = 123
        stopped = False

        def __init__(self, *args: object, **kwargs: object) -> None:
            state.touch()

        def poll(self) -> int | None:
            return 0 if self.stopped else None

        def terminate(self) -> None:
            self.stopped = True

        def wait(self, *, timeout: float = 0) -> int:
            return 0

    class Bridge:
        def __init__(self, pid: int, nonce: str) -> None:
            entered.set()
            assert release.wait(3)

        def close(self) -> None:
            closed.append(True)

    monkeypatch.setattr(subprocess, "Popen", Child)
    monkeypatch.setattr(macos_native, "NativeBridge", Bridge)

    async def run() -> None:
        task = asyncio.create_task(macos_cli.launch(tmp_path / "app", state))
        assert await asyncio.to_thread(entered.wait, 3)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed == [True]

    asyncio.run(run())
