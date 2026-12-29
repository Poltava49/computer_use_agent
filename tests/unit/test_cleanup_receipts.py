# Copyright 2026 Computer Use Agent contributors
"""Independent receipt outcomes from the approved lifecycle facade contract."""

import asyncio
import importlib
import signal
import threading
from collections.abc import Awaitable, Callable
from types import ModuleType
from unittest.mock import patch

import pytest


def api() -> ModuleType:
    return importlib.import_module("computer_use_agent.lifecycle")


async def terminal(
    perform: Callable[[], Awaitable[None]], mode: str = "sigterm"
) -> BaseException | None:
    module = api()
    loop = asyncio.get_running_loop()
    callbacks: list[Callable[[], None]] = []
    ready = asyncio.Event()
    before = module.stop_event()

    async def operation() -> None:
        ready.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await perform()

    with (
        patch.object(
            loop,
            "add_signal_handler",
            side_effect=lambda _sig, cb: callbacks.append(cb),
        ),
        patch.object(loop, "remove_signal_handler", return_value=True),
        patch.object(signal, "signal"),
    ):
        task = asyncio.create_task(module.supervise(operation()))
        try:
            await ready.wait()
            if mode == "sigterm":
                callbacks[0]()
            else:
                task.cancel()
            results = await asyncio.gather(task, return_exceptions=True)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    assert module.stop_event() is before
    result = results[0]
    return result if isinstance(result, BaseException) else None


@pytest.mark.parametrize(
    "kind",
    [
        "empty",
        "complete",
        "nested",
        "failed",
        "incomplete",
        "cancel_unknown",
        "cancel_complete",
        "cancel_failed",
        "outside",
    ],
)
@pytest.mark.parametrize("mode", ["sigterm", "external"])
def test_receipt_classification_and_error_identity(  # noqa: C901 -- closed outcome table shares one owned operation.
    kind: str, mode: str
) -> None:
    async def run() -> None:  # noqa: C901 -- explicit contract table avoids separate mutable fixtures.
        module = api()
        failure = RuntimeError("synthetic-operation-error")

        async def perform() -> None:
            if kind == "outside":
                handle = module.cleanup_step()
                handle.fail()
                handle.complete()
            else:
                with module.cleanup_scope():
                    if kind == "nested":
                        with module.cleanup_scope():
                            module.cleanup_step().complete()
                    if kind not in {"empty", "cancel_unknown"}:
                        handle = module.cleanup_step()
                        if kind in {"failed", "cancel_failed"}:
                            handle.fail()
                        if kind != "incomplete":
                            handle.complete()
                    if kind.startswith("cancel_"):
                        raise asyncio.CancelledError from None
            raise failure from None

        observed = await terminal(perform, mode)
        if mode == "external":
            if kind.startswith("cancel_"):
                assert isinstance(observed, asyncio.CancelledError)
            else:
                assert observed is failure
        elif kind in {"empty", "complete", "nested", "cancel_complete"}:
            assert isinstance(observed, module.ShutdownError)
            assert str(observed) == ""
        elif kind.startswith("cancel_"):
            assert isinstance(observed, Exception)
            assert not isinstance(observed, module.ShutdownError)
        else:
            assert observed is failure

    asyncio.run(asyncio.wait_for(run(), timeout=5))


@pytest.mark.parametrize("first", ["failed", "unknown"])
def test_later_success_does_not_clear_bad_boundary(first: str) -> None:
    async def run() -> None:
        module = api()
        failure = RuntimeError("synthetic-late-error")

        async def perform() -> None:
            with module.cleanup_scope():
                handle = module.cleanup_step()
                if first == "failed":
                    handle.fail()
                with module.cleanup_scope():
                    module.cleanup_step().complete()
            with module.cleanup_scope():
                module.cleanup_step().complete()
            raise failure from None

        assert await terminal(perform) is failure

    asyncio.run(run())


def test_scope_exception_preserves_identity_without_supervisor() -> None:
    module = api()
    failure = RuntimeError("synthetic-standalone")

    def fail() -> None:
        with module.cleanup_scope():
            module.cleanup_step().fail()
            raise failure

    with pytest.raises(RuntimeError) as caught:
        fail()
    assert caught.value is failure


def test_nested_supervisor_does_not_reuse_parent_phase_or_ledger() -> None:
    async def run() -> None:
        module = api()
        parent_error = RuntimeError("parent-operation")
        inner_error = RuntimeError("inner-operation")

        async def inner() -> None:
            with module.cleanup_scope():
                module.cleanup_step().fail()
                raise inner_error

        async def perform() -> None:
            with module.cleanup_scope():
                with pytest.raises(RuntimeError) as caught:
                    await module.supervise(inner())
                assert caught.value is inner_error
                module.cleanup_step().complete()
            raise parent_error from None

        observed = await terminal(perform)
        assert isinstance(observed, module.ShutdownError)

    asyncio.run(run())


def test_read_worker_context_does_not_become_cleanup_phase() -> None:
    async def run() -> None:
        module = api()
        worker_ready = asyncio.Event()
        release = asyncio.Event()
        failure = RuntimeError("synthetic-operation")

        async def perform() -> None:
            # This child captures phase=false before its parent enters finally.
            async def earlier_read() -> None:
                worker_ready.set()
                await release.wait()
                module.cleanup_step().fail()

            read = asyncio.create_task(earlier_read())
            await worker_ready.wait()
            with module.cleanup_scope():
                release.set()
                await read
                module.cleanup_step().complete()
            raise failure from None

        assert isinstance(await terminal(perform), module.ShutdownError)

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["worker", "session"])
def test_actual_cleanup_error_masking_stays_failed_after_outer_success(
    kind: str,
) -> None:
    async def run() -> None:
        module = api()
        macos = importlib.import_module("computer_use_agent.macos")
        sessions = importlib.import_module("computer_use_agent.window_session")
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        release = threading.Event()

        def failed_close() -> None:
            loop.call_soon_threadsafe(entered.set)
            if not release.wait(5):
                raise TimeoutError
            message = "synthetic-cleanup-failure"
            raise RuntimeError(message)

        class Reader:
            def close(self) -> None:
                failed_close()

            def read(self) -> None:
                pytest.fail("No desktop read in the receipt stand")

        async def perform() -> None:
            owner = asyncio.current_task()
            assert owner is not None

            async def interrupt_cleanup() -> None:
                await entered.wait()
                owner.cancel()
                release.set()

            controller = asyncio.create_task(interrupt_cleanup())
            try:
                with module.cleanup_scope():
                    if kind == "worker":
                        await macos._worker(failed_close)  # noqa: SLF001 -- actual retained-worker masking boundary.
                    else:
                        await sessions.WindowSession(Reader()).close()
            finally:
                release.set()
                await controller
                with module.cleanup_scope():
                    module.cleanup_step().complete()

        observed = await terminal(perform)
        assert isinstance(observed, module.CleanupError)
        assert str(observed) == ""

    asyncio.run(asyncio.wait_for(run(), timeout=8))


def test_parallel_supervisors_keep_opposite_receipts_isolated() -> None:
    async def run() -> None:
        module = api()
        loop = asyncio.get_running_loop()
        callbacks: list[Callable[[], None]] = []
        ready = [asyncio.Event(), asyncio.Event()]
        failures = [RuntimeError("first"), RuntimeError("second")]

        async def operation(index: int) -> None:
            ready[index].set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                with module.cleanup_scope():
                    handle = module.cleanup_step()
                    if index:
                        handle.fail()
                    else:
                        handle.complete()
                raise failures[index] from None

        with (
            patch.object(
                loop,
                "add_signal_handler",
                side_effect=lambda _sig, cb: callbacks.append(cb),
            ),
            patch.object(loop, "remove_signal_handler", return_value=True),
            patch.object(signal, "signal"),
        ):
            first = asyncio.create_task(module.supervise(operation(0)))
            await ready[0].wait()
            second = asyncio.create_task(module.supervise(operation(1)))
            await ready[1].wait()
            callbacks[0]()
            callbacks[1]()
            observed = await asyncio.gather(first, second, return_exceptions=True)
        assert isinstance(observed[0], module.ShutdownError)
        assert observed[1] is failures[1]

    asyncio.run(asyncio.wait_for(run(), timeout=5))
