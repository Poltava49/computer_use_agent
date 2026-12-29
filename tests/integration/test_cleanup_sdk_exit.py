# Copyright 2026 Computer Use Agent contributors
"""Actual pipe/SDK adapter preserves exit provenance without real SDK IO."""

import asyncio
import errno
import importlib
import os
import signal
from types import TracebackType
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.mark.parametrize(
    "mode", ["normal", "passthrough", "suppress", "new_error", "new_group", "cancel"]
)
def test_actual_stdio_exit_receipt_cannot_be_erased_by_pipe_close(  # noqa: C901, PLR0915 -- one owned pipe fixture preserves exit ordering.
    mode: str,
) -> None:
    async def run() -> None:  # noqa: C901, PLR0915 -- SDK triple/FD/terminal checks share one context.
        lifecycle = importlib.import_module("computer_use_agent.lifecycle")
        stdio = importlib.import_module("computer_use_agent.stdio_input")
        loop = asyncio.get_running_loop()
        callbacks: list[Callable[[], None]] = []
        ready = asyncio.Event()
        first = RuntimeError("synthetic-body-error")
        second: Exception = RuntimeError("synthetic-exit-error")
        if mode == "new_group":
            second = ExceptionGroup("synthetic-exit-group", [second])
        closed: list[bool] = []
        duplicates: list[int] = []
        original_dup = os.dup
        readfd, writefd = os.pipe()

        class Input:
            def fileno(self) -> int:
                return readfd

        class SDK:
            async def __aenter__(self) -> tuple[object, object]:
                return object(), object()

            async def __aexit__(
                self,
                kind: type[BaseException] | None,
                value: BaseException | None,
                trace: TracebackType | None,
            ) -> bool:
                assert kind is type(first)
                assert value is first
                assert trace is not None
                if mode == "passthrough":
                    raise first
                if mode in {"new_error", "new_group"}:
                    raise second
                if mode == "cancel":
                    raise asyncio.CancelledError
                return mode == "suppress"

        def duplicate(fd: int) -> int:
            result = original_dup(fd)
            duplicates.append(result)
            return result

        async def operation() -> None:
            async with stdio.stdio_server(on_closed=lambda: closed.append(True)):
                ready.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    raise first from None

        observed: BaseException | None = None
        with (
            patch.object(stdio.sys, "stdin", Input()),
            patch.object(stdio, "sdk_stdio_server", side_effect=lambda **_kw: SDK()),
            patch.object(stdio.os, "dup", side_effect=duplicate),
            patch.object(
                loop,
                "add_signal_handler",
                side_effect=lambda _sig, cb: callbacks.append(cb),
            ),
            patch.object(loop, "remove_signal_handler", return_value=True),
            patch.object(signal, "signal"),
        ):
            supervisor = asyncio.create_task(lifecycle.supervise(operation()))
            try:
                await ready.wait()
                callbacks[0]()
                results = await asyncio.gather(supervisor, return_exceptions=True)
                observed = results[0] if isinstance(results[0], BaseException) else None
            finally:
                if not supervisor.done():
                    supervisor.cancel()
                    await asyncio.gather(supervisor, return_exceptions=True)
                os.close(readfd)
                os.close(writefd)
        assert closed == [True]
        assert len(duplicates) == 1
        with pytest.raises(OSError) as caught:  # noqa: PT011 -- errno is checked instead of locale-dependent OS text.
            os.fstat(duplicates[0])
        assert caught.value.errno == errno.EBADF
        if mode in {"normal", "passthrough", "suppress"}:
            assert isinstance(observed, lifecycle.ShutdownError)
        elif mode == "cancel":
            assert isinstance(observed, Exception)
            assert not isinstance(observed, lifecycle.ShutdownError)
        else:
            assert observed is second

    asyncio.run(asyncio.wait_for(run(), timeout=8))
