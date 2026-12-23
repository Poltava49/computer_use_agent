# Copyright 2026 Computer Use Agent contributors
"""Bounded startup diagnostics and descriptor lifetime regressions."""

from __future__ import annotations

import asyncio
import dataclasses
import fcntl
import importlib.util
import json
import os
import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from collections.abc import Callable

import pytest

_MARKER = "SECRET"
_STDERR_NAME = "_stderr"
_READ_FD_NAME = "_read_fd"
_REPLY_NAME = "_reply"
_PROMPT_LIMIT = 32768
_PATH = Path(__file__).parents[1] / "fixtures/picker_startup_diagnostics.py"
_SPEC = importlib.util.spec_from_file_location("picker_diagnostics_unit", _PATH)
assert _SPEC is not None
assert _SPEC.loader is not None
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)


def test_failure_strict_and_safe() -> None:
    snapshot = _MODULE.FailureSnapshot(
        1,
        "direct",
        "APP",
        "deadline",
        0,
        0,
        stderr_eof=False,
        stderr_secret_seen=False,
        stderr_traceback_seen=False,
        exit_state="exit_not_observed",
        exit_code=None,
        initialize_state="not_applicable",
    )
    first = snapshot.to_dict()
    first["code"] = "SECRET"
    assert snapshot.to_dict()["code"] == "deadline"
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.FailureSnapshot.from_dict({**snapshot.to_dict(), "raw": "SECRET"})
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.FailureSnapshot.from_dict({**snapshot.to_dict(), "pty_bytes": True})


def test_prompt_and_revoke() -> None:
    async def run() -> None:
        reader, writer = os.pipe()
        original = os.get_blocking(reader)
        child = _Child()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        observer = diagnostics.observe_child(child)
        os.write(writer, b"Reply APP N\n> ")
        reply = await _MODULE.await_prompt(reader, "APP", observer, diagnostics)
        assert reply == b"APP 0\n"
        assert os.get_blocking(reader) is original
        diagnostics.revoke_prompt()
        stderr.feed_eof()
        child.exited.set()
        cleanup = await diagnostics.close("not_applicable")
        assert cleanup.code == "completed"
        os.close(reader)
        os.close(writer)

    asyncio.run(run())


class _Child:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.exited = asyncio.Event()
        self.waits = 0

    async def wait(self) -> int:
        self.waits += 1
        await self.exited.wait()
        self.returncode = 0
        return 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", True),
        ("transport", "SECRET"),
        ("phase", "SECRET"),
        ("code", "SECRET"),
        ("pty_bytes", -1),
        ("pty_bytes", 32770),
        ("stderr_bytes", 1.0),
        ("stderr_eof", 1),
        ("exit_code", 0),
        ("initialize_state", "pending"),
        ("exit_state", "alive"),
    ],
)
def test_invalid_failure_fields(field: str, value: object) -> None:
    data = _failure_data()
    data[field] = value
    with pytest.raises(ValueError, match=r"^Invalid diagnostics$") as captured:
        _MODULE.FailureSnapshot(**data)
    assert "SECRET" not in str(captured.value)


def _failure_data() -> dict[str, object]:
    return {
        "schema_version": 1,
        "transport": "direct",
        "phase": "APP",
        "code": "deadline",
        "pty_bytes": 0,
        "stderr_bytes": 0,
        "stderr_eof": False,
        "stderr_secret_seen": False,
        "stderr_traceback_seen": False,
        "exit_state": "exit_not_observed",
        "exit_code": None,
        "initialize_state": "not_applicable",
    }


@pytest.mark.parametrize("data", [{}, {"SECRET": "SECRET"}])
def test_direct_constructor_missing_extra_generic(data: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"^Invalid diagnostics$"):
        _MODULE.FailureSnapshot(**data)


def test_frozen_and_exit_bounds() -> None:
    data = _failure_data()
    data.update(exit_state="exit_observed", exit_code=-255)
    snapshot = _MODULE.FailureSnapshot.from_dict(data)
    assert snapshot.exit_code == data["exit_code"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        snapshot.code = "SECRET"
    data["exit_code"] = 256
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.FailureSnapshot.from_dict(data)


@pytest.mark.parametrize(
    ("raw", "phase", "expected"),
    [
        (b"Reply APP N\n> ", "APP", b"APP 0\n"),
        (b"Reply WINDOW N\n> ", "WINDOW", b"WINDOW 0\n"),
        (
            b"CONFIRM 00000000-0000-0000-0000-000000000000\n> ",
            "CONFIRM",
            b"CONFIRM 00000000-0000-0000-0000-000000000000\n",
        ),
    ],
)
def test_prompt_replies(raw: bytes, phase: str, expected: bytes) -> None:
    async def run() -> None:
        fd, writer = os.pipe()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        try:
            os.write(writer, raw)
            assert (
                await _MODULE.await_prompt(fd, phase, observer, diagnostics) == expected
            )
        finally:
            diagnostics.revoke_prompt()
            stderr.feed_eof()
            child.exited.set()
            await diagnostics.close("not_applicable")
            os.close(fd)
            os.close(writer)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("raw", "phase", "code"),
    [
        (b"SECRET\x1b> ", "APP", "prompt_ansi"),
        (b"Reply WINDOW N\n> ", "APP", "phase_guard"),
        (b"CONFIRM SECRET\n> ", "CONFIRM", "challenge_guard"),
        (b"x" * 32769, "APP", "prompt_limit"),
        (b"", "APP", "pty_eof"),
    ],
)
def test_prompt_failures_safe(raw: bytes, phase: str, code: str) -> None:
    async def run() -> None:
        fd, writer = os.pipe()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        try:
            os.write(writer, raw) if len(raw) < _PROMPT_LIMIT else None
            if len(raw) >= _PROMPT_LIMIT:
                # Queue bounded chunks without blocking the owner event loop.
                async def produce() -> None:
                    for offset in range(0, len(raw), 4096):
                        os.write(writer, raw[offset : offset + 4096])
                        await _checkpoint()

                producer = asyncio.create_task(produce())
            else:
                producer = None
            if not raw:
                os.close(writer)
                writer = -1
            with pytest.raises(_MODULE.StartupDiagnosticError) as captured:
                await _MODULE.await_prompt(fd, phase, observer, diagnostics)
            if producer is not None:
                await producer
            assert diagnostics.failure.code == code
            assert "SECRET" not in repr(diagnostics.failure)
            assert "SECRET" not in str(captured.value)
        finally:
            diagnostics.revoke_prompt()
            stderr.feed_eof()
            child.exited.set()
            await diagnostics.close("not_applicable")
            os.close(fd)
            if writer != -1:
                os.close(writer)

    asyncio.run(run())


def test_stderr_queued_tail_after_exit() -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        child.exited.set()
        await observer.task
        stderr.feed_data(b"SECR")
        stderr.feed_data(b"ET\nTrace")
        stderr.feed_data(b"back")
        stderr.feed_eof()
        cleanup = await diagnostics.close("not_applicable")
        assert cleanup.stderr_joined is True
        assert diagnostics.stderr_eof is True
        assert diagnostics.stderr_secret_seen is True
        assert diagnostics.stderr_traceback_seen is True
        assert cleanup.stderr_validation == "forbidden"
        assert cleanup.code == "error"
        assert diagnostics.failure is None
        assert child.waits == 1

    asyncio.run(run())


@pytest.mark.parametrize("transport", ["sdk", "direct"])
def test_stderr_overflow_scans_suffix(transport: str) -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics(transport)
        if transport == "direct":
            reader = asyncio.StreamReader()
            diagnostics.bind_direct_stderr(reader)
            reader.feed_data(b"x" * 32769 + b"SECRETTraceback")
            reader.feed_eof()
        else:
            writer = diagnostics.bind_sdk_stderr()
            # Own duplicate models SDK's inherited child stderr descriptor.
            duplicate = os.dup(writer.fileno())
        child = _Child()
        diagnostics.observe_child(child)
        child.exited.set()
        if transport == "sdk":

            async def produce() -> None:
                for _ in range(9):
                    os.write(duplicate, b"x" * 4096)
                    await _checkpoint()
                os.write(duplicate, b"SECRETTraceback")
                os.close(duplicate)

            await produce()
        cleanup = await diagnostics.close(
            "completed" if transport == "sdk" else "not_applicable"
        )
        assert diagnostics.stderr_secret_seen is True
        assert diagnostics.stderr_traceback_seen is True
        assert diagnostics.stderr_eof is True
        assert cleanup.stderr_validation == "limit"
        assert cleanup.code == "error"

    asyncio.run(run())


async def _checkpoint() -> None:
    reached = asyncio.get_running_loop().create_future()
    asyncio.get_running_loop().call_soon(reached.set_result, None)
    await reached


@pytest.mark.parametrize(
    "mode", ["deadline", "post_read", "pre_return", "cancel", "exit"]
)
def test_priority_and_fixed_deadline(
    mode: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        fd, writer = os.pipe()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        clock = [0.0]
        monkeypatch.setattr(_MODULE, "_now", lambda: clock[0])
        loop = asyncio.get_running_loop()
        registered = asyncio.Event()
        original_add = loop.add_reader

        def arm(
            descriptor: int, callback: Callable[..., object], *args: object
        ) -> None:
            original_add(descriptor, callback, *args)
            if descriptor == fd:
                registered.set()

        monkeypatch.setattr(loop, "add_reader", arm)
        task = asyncio.create_task(
            _MODULE.await_prompt(fd, "APP", observer, diagnostics)
        )
        try:
            await registered.wait()
            await _activate_mode(
                mode,
                fd=fd,
                writer=writer,
                child=child,
                observed=observer.task,
                clock=clock,
                diagnostics=diagnostics,
                task=task,
                monkeypatch=monkeypatch,
            )
            if mode == "cancel":
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                with pytest.raises(_MODULE.StartupDiagnosticError):
                    await task
            expected = "cancelled" if mode == "cancel" else "deadline"
            if mode == "exit":
                expected = "child_exit"
            assert diagnostics.failure.code == expected
            assert diagnostics.failure.exit_state == (
                "exit_observed" if mode == "exit" else "exit_not_observed"
            )
            frozen = diagnostics.failure.to_dict()
            stderr.feed_data(b"SECRET")
            stderr.feed_eof()
            child.exited.set()
            cleanup = await diagnostics.close("not_applicable")
            assert diagnostics.failure.to_dict() == frozen
            assert cleanup.stderr_validation == "forbidden"
        finally:
            diagnostics.revoke_prompt()
            os.close(fd)
            os.close(writer)

    asyncio.run(asyncio.wait_for(run(), 3))


def test_stale_callback_and_finally_after_descriptor_reuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        fd, writer = os.pipe()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        loop = asyncio.get_running_loop()
        registered = asyncio.Event()
        original_add = loop.add_reader
        captured: list[tuple[Callable[..., object], tuple[object, ...]]] = []
        original_flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        original_fcntl = fcntl.fcntl
        restores: list[int] = []

        def track_flags(descriptor: int, command: int, value: int = 0) -> int:
            if descriptor == fd and command == fcntl.F_SETFL:
                restores.append(value)
            return original_fcntl(descriptor, command, value)

        def arm(
            descriptor: int, callback: Callable[..., object], *args: object
        ) -> None:
            original_add(descriptor, callback, *args)
            if descriptor == fd:
                captured.append((callback, args))
                registered.set()

        monkeypatch.setattr(fcntl, "fcntl", track_flags)
        monkeypatch.setattr(loop, "add_reader", arm)
        task = asyncio.create_task(
            _MODULE.await_prompt(fd, "APP", observer, diagnostics)
        )
        await registered.wait()
        diagnostics.revoke_prompt()
        assert restores == [original_flags]
        assert original_fcntl(fd, fcntl.F_GETFL) == original_flags
        os.close(fd)
        new_reader, new_writer = os.pipe()
        if new_reader != fd:
            os.dup2(new_reader, fd)
            os.close(new_reader)
        syscalls = _reject_syscalls(monkeypatch)
        callback, args = captured[0]
        callback(*args)
        diagnostics.revoke_prompt()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        stderr.feed_eof()
        child.exited.set()
        await diagnostics.close("not_applicable")
        assert syscalls == []
        assert restores == [original_flags]
        os.close(fd)
        os.close(writer)
        os.close(new_writer)

    asyncio.run(asyncio.wait_for(run(), 3))


@pytest.mark.parametrize("chunk", [b"\xe2\x82\xac", b"\xff", b"\xe2\x82"])
def test_sdk_strict_decoder_split_and_final(chunk: bytes) -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("sdk")
        writer = diagnostics.bind_sdk_stderr()
        duplicate = os.dup(writer.fileno())
        child = _Child()
        diagnostics.observe_child(child)
        for byte in chunk:
            os.write(duplicate, bytes([byte]))
            await _checkpoint()
        os.close(duplicate)
        child.exited.set()
        cleanup = await diagnostics.close("completed")
        expected = "passed" if chunk == b"\xe2\x82\xac" else "decode_error"
        assert cleanup.stderr_validation == expected
        assert diagnostics.stderr_eof is True
        assert diagnostics.failure is None

    asyncio.run(asyncio.wait_for(run(), 3))


class _Wake(Protocol):
    def wake(self) -> None: ...


async def _activate_mode(
    mode: str,
    *,
    fd: int,
    writer: int,
    child: _Child,
    observed: asyncio.Task[int],
    clock: list[float],
    diagnostics: _Wake,
    task: asyncio.Task[bytes],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if mode == "post_read":
        original_read = os.read

        def late_read(descriptor: int, count: int) -> bytes:
            data = original_read(descriptor, count)
            if descriptor == fd:
                clock[0] = 5.0
            return data

        monkeypatch.setattr(os, "read", late_read)
        os.write(writer, b"Reply APP N\n> ")
    elif mode == "pre_return":
        original_reply = cast(
            "Callable[[bytearray, str], tuple[bytes | None, str | None]]",
            getattr(_MODULE, _REPLY_NAME),
        )

        def late_reply(raw: bytearray, phase: str) -> tuple[bytes | None, str | None]:
            result = original_reply(raw, phase)
            if result[0] is not None:
                clock[0] = 5.0
            return result

        monkeypatch.setattr(_MODULE, "_reply", late_reply)
        os.write(writer, b"Reply APP N\n> ")
    elif mode == "exit":
        child.exited.set()
        await observed
        os.write(writer, b"Reply APP N\n> ")
    else:
        clock[0] = 5.0
        diagnostics.wake()
        if mode == "cancel":
            task.cancel()


def _reject_syscalls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    syscalls: list[str] = []

    def forbidden_read(descriptor: int, count: int) -> bytes:
        syscalls.append("read")
        raise AssertionError

    def forbidden_flags(descriptor: int, command: int, value: int = 0) -> int:
        syscalls.append("fcntl")
        raise AssertionError

    def forbidden_blocking(descriptor: int, blocking: object) -> None:
        syscalls.append("set_blocking")
        raise AssertionError

    monkeypatch.setattr(os, "read", forbidden_read)
    monkeypatch.setattr(fcntl, "fcntl", forbidden_flags)
    monkeypatch.setattr(os, "set_blocking", forbidden_blocking)
    return syscalls


def test_owner_loop_and_foreign_observer_guards() -> None:
    retained: list[object] = []

    async def create() -> None:
        diagnostics = _MODULE.StartupDiagnostics("direct")
        retained.append(diagnostics)
        foreign = _MODULE.StartupDiagnostics("direct")
        child = _Child()
        observer = foreign.observe_child(child)
        fd, writer = os.pipe()
        try:
            with pytest.raises(ValueError, match="Invalid diagnostics"):
                await _MODULE.await_prompt(fd, "APP", observer, diagnostics)
        finally:
            child.exited.set()
            await observer.task
            os.close(fd)
            os.close(writer)

    asyncio.run(create())
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        cast("_Wake", retained[0]).wake()


def test_initial_flags_error_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        operations: list[int] = []

        def fail_flags(fd: int, command: int, value: int = 0) -> int:
            operations.append(command)
            raise OSError(_MARKER)

        monkeypatch.setattr(fcntl, "fcntl", fail_flags)
        with pytest.raises(_MODULE.StartupDiagnosticError) as captured:
            await _MODULE.await_prompt(123, "APP", observer, diagnostics)
        assert diagnostics.failure.code == "pty_io"
        assert diagnostics.failure.pty_bytes == 0
        assert operations == [fcntl.F_GETFL]
        diagnostics.revoke_prompt()
        assert operations == [fcntl.F_GETFL]
        assert "SECRET" not in str(captured.value)
        stderr.feed_eof()
        child.exited.set()
        await diagnostics.close("not_applicable")

    asyncio.run(run())


def test_restore_failure_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        fd, writer = os.pipe()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        original = fcntl.fcntl
        attempts: list[int] = []

        def fail_restore(descriptor: int, command: int, value: int = 0) -> int:
            if descriptor == fd and command == fcntl.F_SETFL:
                attempts.append(value)
                raise OSError(_MARKER)
            return original(descriptor, command, value)

        monkeypatch.setattr(fcntl, "fcntl", fail_restore)
        os.write(writer, b"Reply APP N\n> ")
        assert (
            await _MODULE.await_prompt(fd, "APP", observer, diagnostics) == b"APP 0\n"
        )
        diagnostics.revoke_prompt()
        stderr.feed_eof()
        child.exited.set()
        cleanup = await diagnostics.close("not_applicable")
        assert len(attempts) == 1
        assert cleanup.code == "error"
        assert cleanup.prompt_reader_closed is False
        os.close(fd)
        os.close(writer)

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["read", "decode", "close", "timeout"])
def test_stderr_ordinary_errors_closed(
    mode: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("sdk")
        writer = diagnostics.bind_sdk_stderr()
        duplicate = os.dup(writer.fileno())
        child = _Child()
        diagnostics.observe_child(child)
        child.exited.set()
        _inject_stderr_fault(mode, diagnostics, monkeypatch)
        os.write(duplicate, b"x")
        os.close(duplicate)
        cleanup = await diagnostics.close("completed")
        assert cleanup.code != "completed"
        assert "SECRET" not in repr(cleanup)
        if mode == "read":
            assert cleanup.stderr_validation == "io_error"
        if mode == "decode":
            assert cleanup.stderr_validation == "decode_error"
        if mode == "close":
            assert cleanup.owned_fds_closed is False
        if mode == "timeout":
            assert cleanup.code == "timeout"
        assert await diagnostics.close("completed") is cleanup

    asyncio.run(asyncio.wait_for(run(), 3))


def _broken_decode(data: bytes, *, final: bool) -> str:
    raise RuntimeError(_MARKER)


def _inject_stderr_fault(
    mode: str,
    diagnostics: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if mode == "read":

        def fail_read(fd: int, count: int) -> bytes:
            raise RuntimeError(_MARKER)

        monkeypatch.setattr(os, "read", fail_read)
    elif mode == "decode":
        state = getattr(diagnostics, _STDERR_NAME)
        decoder = state.decoder
        monkeypatch.setattr(decoder, "decode", _broken_decode)
    elif mode == "close":
        original_close = os.close
        read_fd = getattr(diagnostics, _READ_FD_NAME)

        def fail_close(fd: int) -> None:
            original_close(fd)
            if fd == read_fd:
                raise OSError(_MARKER)

        monkeypatch.setattr(os, "close", fail_close)
    else:
        monkeypatch.setattr(_MODULE, "_CLOSE_SECONDS", 0)


def test_sdk_effective_alternate_encoding(monkeypatch: pytest.MonkeyPatch) -> None:
    async def run() -> None:
        original = os.fdopen

        def utf16_writer(fd: int, mode: str) -> object:
            return original(fd, mode, encoding="utf-16-le", errors="strict")

        monkeypatch.setattr(os, "fdopen", utf16_writer)
        diagnostics = _MODULE.StartupDiagnostics("sdk")
        writer = diagnostics.bind_sdk_stderr()
        duplicate = os.dup(writer.fileno())
        child = _Child()
        diagnostics.observe_child(child)
        for chunk in ("SECR", "ET", "Trace", "back"):
            os.write(duplicate, chunk.encode("utf-16-le"))
            await _checkpoint()
        os.close(duplicate)
        child.exited.set()
        cleanup = await diagnostics.close("completed")
        assert cleanup.stderr_validation == "forbidden"
        assert diagnostics.stderr_secret_seen is True
        assert diagnostics.stderr_traceback_seen is True
        assert diagnostics.stderr_eof is True

    asyncio.run(asyncio.wait_for(run(), 3))


def test_direct_does_not_decode_invalid_utf8() -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        diagnostics.observe_child(child)
        stderr.feed_data(b"\xff\xfe")
        stderr.feed_eof()
        child.exited.set()
        cleanup = await diagnostics.close("not_applicable")
        assert cleanup.stderr_validation == "passed"
        assert cleanup.code == "completed"

    asyncio.run(run())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema_version", True),
        ("code", "SECRET"),
        ("prompt_reader_closed", 1),
        ("stderr_joined", False),
        ("exit_observer_joined", False),
        ("owned_fds_closed", False),
        ("sdk_unwind", "error"),
        ("stderr_validation", "incomplete"),
    ],
)
def test_cleanup_rejects_false_completed(field: str, value: object) -> None:
    data: dict[str, object] = {
        "schema_version": 1,
        "code": "completed",
        "prompt_reader_closed": True,
        "stderr_joined": True,
        "exit_observer_joined": True,
        "owned_fds_closed": True,
        "sdk_unwind": "completed",
        "stderr_validation": "passed",
    }
    data[field] = value
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.CleanupSnapshot.from_dict(data)


def test_initialize_early_and_observer_failure() -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("sdk")
        diagnostics.bind_sdk_stderr()
        child = _Child()
        observer = diagnostics.observe_child(child)
        initializing = asyncio.create_task(_checkpoint())
        await initializing
        fd, writer = os.pipe()
        try:
            with pytest.raises(_MODULE.StartupDiagnosticError):
                await _MODULE.await_prompt(
                    fd, "APP", observer, diagnostics, initializing
                )
            assert diagnostics.failure.code == "initialize_early"
            assert diagnostics.failure.initialize_state == "finished"
            child.exited.set()
            await diagnostics.close("completed")
        finally:
            os.close(fd)
            os.close(writer)

    asyncio.run(run())


def test_callback_runtime_error_does_not_log_raw(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def run() -> None:
        fd, writer = os.pipe()
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        failures: list[dict[str, object]] = []
        asyncio.get_running_loop().set_exception_handler(
            lambda _loop, context: failures.append(context),
        )
        original = os.read

        def fail_read(descriptor: int, count: int) -> bytes:
            if descriptor == fd:
                raise RuntimeError(_MARKER)
            return original(descriptor, count)

        monkeypatch.setattr(os, "read", fail_read)
        os.write(writer, b"x")
        with pytest.raises(_MODULE.StartupDiagnosticError):
            await _MODULE.await_prompt(fd, "APP", observer, diagnostics)
        assert diagnostics.failure.code == "pty_io"
        assert failures == []
        stderr.feed_eof()
        child.exited.set()
        await diagnostics.close("not_applicable")
        os.close(fd)
        os.close(writer)

    asyncio.run(asyncio.wait_for(run(), 3))


def test_stderr_decoder_retained_state_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    class RetainingDecoder:
        def decode(self, chunk: bytes, *, final: bool) -> str:
            return ""

        def getstate(self) -> tuple[bytes, int]:
            return b"x" * 32769, 0

    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("sdk")
        writer = diagnostics.bind_sdk_stderr()
        state = getattr(diagnostics, _STDERR_NAME)
        monkeypatch.setattr(state, "decoder", RetainingDecoder())
        duplicate = os.dup(writer.fileno())
        child = _Child()
        diagnostics.observe_child(child)
        os.write(duplicate, b"x")
        os.close(duplicate)
        child.exited.set()
        cleanup = await diagnostics.close("completed")
        assert cleanup.stderr_validation == "limit"
        assert cleanup.code == "error"

    asyncio.run(asyncio.wait_for(run(), 3))


@pytest.mark.parametrize("value", [[], {}, True, 1, None])
def test_unhashable_enum_fields_generic(value: object) -> None:
    data = _failure_data()
    data["transport"] = value
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.FailureSnapshot.from_dict(data)
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.CleanupSnapshot(
            1,
            "completed",
            prompt_reader_closed=True,
            stderr_joined=True,
            exit_observer_joined=True,
            owned_fds_closed=True,
            sdk_unwind=value,
            stderr_validation="passed",
        )


@pytest.mark.parametrize(
    "code",
    [
        "child_exit",
        "observer_error",
        "prompt_limit",
        "stderr_forbidden",
        "initialize_early",
    ],
)
def test_failure_crossfields(code: str) -> None:
    data = _failure_data()
    data["code"] = code
    with pytest.raises(ValueError, match="Invalid diagnostics"):
        _MODULE.FailureSnapshot.from_dict(data)


def test_sdk_no_initialization_task_is_not_applicable() -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("sdk")
        diagnostics.bind_sdk_stderr()
        child = _Child()
        observer = diagnostics.observe_child(child)
        child.exited.set()
        await observer.task
        fd, writer = os.pipe()
        with pytest.raises(_MODULE.StartupDiagnosticError):
            await _MODULE.await_prompt(fd, "APP", observer, diagnostics)
        assert diagnostics.failure.initialize_state == "not_applicable"
        await diagnostics.close("completed")
        os.close(fd)
        os.close(writer)

    asyncio.run(run())


def test_cancel_close_does_not_invent_timeout() -> None:
    async def run() -> None:
        diagnostics = _MODULE.StartupDiagnostics("direct")
        stderr = asyncio.StreamReader()
        diagnostics.bind_direct_stderr(stderr)
        child = _Child()
        observer = diagnostics.observe_child(child)
        entered = asyncio.Event()
        original_wait = asyncio.wait

        async def gated_wait(
            tasks: set[asyncio.Task[object]],
            **options: float,
        ) -> tuple[set[asyncio.Task[object]], set[asyncio.Task[object]]]:
            entered.set()
            return await original_wait(tasks, timeout=options["timeout"])

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(asyncio, "wait", gated_wait)
            closing = asyncio.create_task(diagnostics.close("not_applicable"))
            await entered.wait()
            closing.cancel()
            cleanup = await closing
        assert cleanup.code == "error"
        assert diagnostics.failure is None
        await asyncio.gather(observer.task, return_exceptions=True)

    asyncio.run(asyncio.wait_for(run(), 3))


@pytest.mark.parametrize(
    ("with_failure", "with_cleanup"),
    [(True, True), (True, False), (False, True), (False, False)],
)
def test_error_traceback_has_one_closed_json_note(
    *,
    with_failure: bool,
    with_cleanup: bool,
) -> None:
    data = _failure_data()
    data.update(code="child_exit", exit_state="exit_observed", exit_code=17)
    failure = _MODULE.FailureSnapshot.from_dict(data) if with_failure else None
    cleanup = (
        _MODULE.CleanupSnapshot(
            1,
            "error",
            prompt_reader_closed=True,
            stderr_joined=True,
            exit_observer_joined=True,
            owned_fds_closed=True,
            sdk_unwind="error",
            stderr_validation="passed",
        )
        if with_cleanup
        else None
    )
    error = _MODULE.StartupDiagnosticError(failure, cleanup)
    expected = {
        "failure": failure.to_dict() if failure is not None else None,
        "cleanup": cleanup.to_dict() if cleanup is not None else None,
    }
    notes = getattr(error, "__notes__", [])
    assert notes == [json.dumps(expected, sort_keys=True, separators=(",", ":"))]
    formatted = "".join(traceback.format_exception(error))
    assert notes[0] in formatted
    if with_failure:
        assert '"code":"child_exit"' in formatted
        assert '"exit_code":17' in formatted
    assert _MARKER not in formatted
    assert "CONFIRM" not in formatted
    assert error.args == ("Picker startup diagnostics failed",)
    assert str(error) == "Picker startup diagnostics failed"


@pytest.mark.parametrize(
    "wrong",
    [
        "failure",
        "cleanup",
        "foreign_method",
        "subclass",
        "subclass_cleanup",
        "exact_invalid",
    ],
)
def test_error_rejects_nonexact_snapshots(wrong: str) -> None:
    class Foreign:
        def to_dict(self) -> dict[str, object]:
            raise AssertionError

    failure: object = None
    cleanup: object = None
    if wrong == "failure":
        failure = _MARKER
    elif wrong == "cleanup":
        cleanup = {"SECRET": "SECRET"}
    elif wrong == "foreign_method":
        failure = Foreign()
    elif wrong == "subclass":
        derived = type(
            "DerivedSnapshot",
            (_MODULE.FailureSnapshot,),
            {
                "__annotations__": _MODULE.FailureSnapshot.__annotations__.copy(),
            },
        )
        failure = derived(**_failure_data())
    elif wrong == "subclass_cleanup":
        derived = type(
            "DerivedCleanup",
            (_MODULE.CleanupSnapshot,),
            {
                "__annotations__": _MODULE.CleanupSnapshot.__annotations__.copy(),
            },
        )
        cleanup = derived(
            1,
            "error",
            prompt_reader_closed=True,
            stderr_joined=True,
            exit_observer_joined=True,
            owned_fds_closed=True,
            sdk_unwind="error",
            stderr_validation="passed",
        )
    else:
        failure = _MODULE.FailureSnapshot.from_dict(_failure_data())
        object.__setattr__(failure, "code", _MARKER)
    with pytest.raises(ValueError, match=r"^Invalid diagnostics$") as captured:
        _MODULE.StartupDiagnosticError(failure, cleanup)
    assert _MARKER not in "".join(traceback.format_exception_only(captured.value))
