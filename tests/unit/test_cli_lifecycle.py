# Copyright 2026 Computer Use Agent contributors
import asyncio
import inspect
import signal
from typing import TYPE_CHECKING

import pytest

from computer_use_agent import lifecycle
from computer_use_agent.checkbox_review import ReviewError
from computer_use_agent.checkbox_review_cli import Terminal
from computer_use_agent.macos import _worker

if TYPE_CHECKING:
    from collections.abc import Callable


def test_sigterm_drains_cleanup_and_restores_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        loop = asyncio.get_running_loop()
        callbacks: dict[int, Callable[[], None]] = {}
        removed: list[int] = []
        monkeypatch.setattr(
            loop, "add_signal_handler", lambda sig, call: callbacks.update({sig: call})
        )
        monkeypatch.setattr(loop, "remove_signal_handler", removed.append)
        previous = signal.getsignal(signal.SIGTERM)
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        done: list[bool] = []

        async def launch() -> None:
            assert lifecycle.stop_event() is not None
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release.wait()
                done.append(True)

        task = asyncio.create_task(lifecycle.supervise(launch()))
        await started.wait()
        callbacks[signal.SIGTERM]()
        await cleaning.wait()
        callbacks[signal.SIGTERM]()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with pytest.raises(lifecycle.ShutdownError):
            await task
        assert done == [True]
        assert removed == [signal.SIGTERM]
        assert signal.getsignal(signal.SIGTERM) == previous
        assert lifecycle.stop_event() is None

    asyncio.run(scenario())


def test_direct_repeated_cancel_drains_same_task() -> None:
    async def scenario() -> None:
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def launch() -> None:
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cleaning.set()
                await release.wait()

        task = asyncio.create_task(lifecycle.supervise(launch()))
        await started.wait()
        task.cancel()
        await cleaning.wait()
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_cleanup_failure_is_not_cancel_success() -> None:
    async def scenario() -> None:
        started = asyncio.Event()

        async def launch() -> None:
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                message = "cleanup failed"
                raise OSError(message)

        task = asyncio.create_task(lifecycle.supervise(launch()))
        await started.wait()
        task.cancel()
        with pytest.raises(OSError, match="cleanup failed"):
            await task

    asyncio.run(scenario())


def test_worker_propagates_stop_context() -> None:

    async def scenario() -> None:
        async def launch() -> None:
            event = lifecycle.stop_event()
            assert event is not None
            assert await _worker(lifecycle.stop_event) is event

        await lifecycle.supervise(launch())

    asyncio.run(scenario())


def test_signal_registration_failure_closes_operation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        def fail(*_args: object) -> None:
            raise OSError

        monkeypatch.setattr(asyncio.get_running_loop(), "add_signal_handler", fail)

        async def launch() -> None:
            pytest.fail("must not start without signal supervision")

        operation = launch()
        with pytest.raises(OSError, match=r"^$"):
            await lifecycle.supervise(operation)
        assert inspect.getcoroutinestate(operation) == inspect.CORO_CLOSED
        assert lifecycle.stop_event() is None

    asyncio.run(scenario())


def test_terminal_stop_interrupts_poll_without_expiring_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    async def scenario() -> None:
        async def launch() -> None:
            terminal = Terminal(-1)
            waits: list[float] = []

            def select(
                _read: object, _write: object, _error: object, timeout: float
            ) -> tuple[list[int], list[int], list[int]]:
                waits.append(timeout)
                event = lifecycle.stop_event()
                assert event is not None
                event.set()
                return [], [], []

            monkeypatch.setattr(
                "computer_use_agent.checkbox_review_cli.select.select", select
            )
            monkeypatch.setattr(
                "computer_use_agent.checkbox_review_cli.time.monotonic", lambda: 10.0
            )
            with pytest.raises(ReviewError):
                terminal._wait(20.0, write=False)  # noqa: SLF001 -- isolate polling without native TTY setup.
            assert waits == [0.1]

        await lifecycle.supervise(launch())

    asyncio.run(scenario())
