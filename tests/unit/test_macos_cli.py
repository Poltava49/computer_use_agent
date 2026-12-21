# Copyright 2026 Computer Use Agent contributors

import asyncio
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from computer_use_agent import macos_cli, macos_native
from computer_use_agent.execution import Session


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
    monkeypatch.setattr(sys, "platform", "darwin")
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


def test_unsupported_platform_never_spawns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("unsupported platform spawned a process")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    with pytest.raises(OSError, match=r"^$"):
        asyncio.run(macos_cli.launch(tmp_path / "app"))


class CleanupChild:
    pid = 123

    def __init__(self, state: Path, stopping: threading.Event) -> None:
        state.touch()
        self.stopping = stopping

    def poll(self) -> None:
        return None

    def terminate(self) -> None:
        self.stopping.set()

    def wait(self, *, timeout: float = 0) -> int:
        return 0


class CleanupBridge:
    def __init__(
        self, entered: threading.Event, release: threading.Event, closed: list[bool]
    ) -> None:
        self.entered, self.release, self.closed = entered, release, closed

    def trusted(self) -> bool:
        return True

    def matches(self) -> bool:
        return True

    def settable(self) -> bool:
        return True

    def read_value(self) -> bool:
        self.entered.set()
        assert self.release.wait(3)
        return False

    def close(self) -> None:
        assert self.release.is_set()
        self.closed.append(True)


def test_repeated_cleanup_cancellation_waits_for_active_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    entered, release, stopping = threading.Event(), threading.Event(), threading.Event()
    closed: list[bool] = []
    state = tmp_path / "state"

    async def serve(session: object) -> None:
        assert isinstance(session, Session)
        task = asyncio.create_task(session.reader.read())
        assert await asyncio.to_thread(entered.wait, 3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    monkeypatch.setattr(
        subprocess, "Popen", lambda *_a, **_k: CleanupChild(state, stopping)
    )
    monkeypatch.setattr(
        macos_native,
        "NativeBridge",
        lambda *_a: CleanupBridge(entered, release, closed),
    )
    monkeypatch.setattr(macos_cli, "serve", serve)

    async def run() -> None:
        task = asyncio.create_task(macos_cli.launch(tmp_path / "app", state))
        assert await asyncio.to_thread(stopping.wait, 3)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        assert not closed
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert closed == [True]

    asyncio.run(run())


def test_cli_private_failure_is_sanitized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    app = tmp_path / "app"
    app.touch()
    monkeypatch.setattr(
        sys, "argv", ["cli", "--test-app", str(app), "--allow-test-window"]
    )

    async def broken(*args: object) -> None:
        message = "SECRET-path-bootstrap"
        raise RuntimeError(message)

    monkeypatch.setattr(macos_cli, "launch", broken)
    with pytest.raises(SystemExit, match="1"):
        macos_cli.main()
    output = capsys.readouterr()
    assert output.err == "test_session_unavailable\n"
    assert "SECRET" not in output.out + output.err


def test_unknown_private_argument_is_sanitized(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["cli", "--SECRET-private"])
    with pytest.raises(SystemExit, match="2"):
        macos_cli.main()
    assert capsys.readouterr().err == "invalid_local_arguments\n"
