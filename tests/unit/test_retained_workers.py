# Copyright 2026 Computer Use Agent contributors

import asyncio
import threading
from contextvars import ContextVar
from unittest.mock import Mock

import pytest

from computer_use_agent._workers import _consume, _worker


def test_worker_copies_context_and_preserves_outcome() -> None:
    marker = ContextVar[object]("marker")
    result = object()
    error = OSError("worker failed")
    expected_calls = 2
    calls = []

    def operation() -> object:
        calls.append(threading.get_ident())
        assert marker.get() is result
        marker.set(object())
        if len(calls) > 1:
            raise error
        return result

    async def run() -> None:
        marker.set(result)
        assert await _worker(operation) is result
        with pytest.raises(OSError, match="worker failed") as exc:
            await _worker(operation)
        assert exc.value is error
        assert marker.get() is result
        assert len(calls) == expected_calls
        assert threading.get_ident() not in calls

    asyncio.run(run())


@pytest.mark.parametrize("fail", [True, False])
def test_repeated_cancellation_retains_single_call(*, fail: bool) -> None:
    entered = threading.Event()
    release = threading.Event()
    calls: list[None] = []

    def operation() -> None:
        calls.append(None)
        entered.set()
        assert release.wait(5)
        if fail:
            raise OSError

    async def run() -> None:
        task = asyncio.create_task(_worker(operation))
        try:
            assert await asyncio.to_thread(entered.wait, 3)
            for _ in range(2):
                task.cancel()
                await asyncio.sleep(0)
                assert not task.done()
        finally:
            release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(calls) == 1

    asyncio.run(run())


def test_consume_retrieves_failure_only_for_completed_futures() -> None:
    async def run() -> None:
        loop = asyncio.get_running_loop()
        done, failed, cancelled = (loop.create_future() for _ in range(3))
        done.set_result(None)
        failed.set_exception(OSError())
        cancelled.cancel()
        for future in (done, failed, cancelled):
            tracked = Mock(wraps=future)
            _consume(tracked)
            if future.cancelled():
                tracked.exception.assert_not_called()
            else:
                tracked.exception.assert_called_once_with()

    asyncio.run(run())
