# Copyright 2026 Computer Use Agent contributors
"""Test-only bounded diagnostics for the two window-picker startup paths."""

from __future__ import annotations

import asyncio
import codecs
import dataclasses
import fcntl
import json
import os
import re
import threading
import time
from typing import TYPE_CHECKING, Literal, Protocol, Self, cast

if TYPE_CHECKING:
    from typing import TextIO

Transport = Literal["sdk", "direct"]
Phase = Literal["APP", "WINDOW", "CONFIRM"]
SdkUnwind = Literal["not_applicable", "completed", "error", "cancelled", "timeout"]
_LIMIT = 32768
_OVERFLOW = _LIMIT + 1
_CHUNK = 4096
_PROMPT_SECONDS = 5
_EXIT_LIMIT = 255
_CLOSE_SECONDS = 2
_CODES = frozenset(
    {
        "deadline",
        "child_exit",
        "pty_eof",
        "pty_io",
        "prompt_limit",
        "prompt_ansi",
        "phase_guard",
        "challenge_guard",
        "stderr_limit",
        "stderr_io",
        "stderr_decode",
        "stderr_forbidden",
        "initialize_early",
        "cancelled",
        "observer_error",
    }
)


def _invalid() -> ValueError:
    return ValueError("Invalid diagnostics")


def _choice(value: object, choices: set[str] | frozenset[str]) -> bool:
    return type(value) is str and value in choices


def _count(value: object) -> bool:
    return type(value) is int and 0 <= value <= _OVERFLOW


class _Snapshot:
    def to_dict(self) -> dict[str, object]:
        return {name: getattr(self, name) for name in type(self).__annotations__}

    @classmethod
    def from_dict(cls, value: object) -> Self:
        if type(value) is not dict:
            raise _invalid()
        data = cast("dict[str, object]", value)
        if set(data) != set(cls.__annotations__):
            raise _invalid()
        return cls(**data)


def _assign(
    instance: _Snapshot, args: tuple[object, ...], kwargs: dict[str, object]
) -> None:
    names = tuple(type(instance).__annotations__)
    if len(args) > len(names) or set(kwargs) - set(names):
        raise _invalid()
    supplied = dict(zip(names, args, strict=False))
    if supplied.keys() & kwargs.keys():
        raise _invalid()
    supplied.update(kwargs)
    if set(supplied) != set(names):
        raise _invalid()
    for name in names:
        object.__setattr__(instance, name, supplied[name])


@dataclasses.dataclass(frozen=True, init=False)
class FailureSnapshot(_Snapshot):
    schema_version: int
    transport: str
    phase: str
    code: str
    pty_bytes: int
    stderr_bytes: int
    stderr_eof: bool
    stderr_secret_seen: bool
    stderr_traceback_seen: bool
    exit_state: str
    exit_code: int | None
    initialize_state: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        _assign(self, args, kwargs)
        self.__post_init__()

    def __post_init__(self) -> None:
        valid = (
            type(self.schema_version) is int
            and self.schema_version == 1
            and _choice(self.transport, {"sdk", "direct"})
            and _choice(self.phase, {"APP", "WINDOW", "CONFIRM"})
            and _choice(self.code, _CODES)
            and _count(self.pty_bytes)
            and _count(self.stderr_bytes)
            and all(
                type(value) is bool
                for value in (
                    self.stderr_eof,
                    self.stderr_secret_seen,
                    self.stderr_traceback_seen,
                )
            )
            and _choice(
                self.exit_state,
                {
                    "exit_not_observed",
                    "exit_observed",
                    "observer_error",
                },
            )
            and _choice(
                self.initialize_state,
                {
                    "not_applicable",
                    "pending",
                    "finished",
                    "cancelled",
                },
            )
        )
        exit_valid = (
            type(self.exit_code) is int
            and -_EXIT_LIMIT <= self.exit_code <= _EXIT_LIMIT
            if self.exit_state == "exit_observed"
            else self.exit_code is None
        )
        if (
            not valid
            or not exit_valid
            or (
                self.transport == "direct" and self.initialize_state != "not_applicable"
            )
        ):
            raise _invalid()

        semantic = {
            "child_exit": self.exit_state == "exit_observed",
            "observer_error": self.exit_state == "observer_error",
            "prompt_limit": self.pty_bytes == _OVERFLOW,
            "stderr_forbidden": self.stderr_secret_seen or self.stderr_traceback_seen,
            "initialize_early": self.initialize_state in {"finished", "cancelled"},
        }
        if not semantic.get(self.code, True):
            raise _invalid()


@dataclasses.dataclass(frozen=True, init=False)
class CleanupSnapshot(_Snapshot):
    schema_version: int
    code: str
    prompt_reader_closed: bool
    stderr_joined: bool
    exit_observer_joined: bool
    owned_fds_closed: bool
    sdk_unwind: str
    stderr_validation: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        _assign(self, args, kwargs)
        self.__post_init__()

    def __post_init__(self) -> None:
        flags = (
            self.prompt_reader_closed,
            self.stderr_joined,
            self.exit_observer_joined,
            self.owned_fds_closed,
        )
        valid = (
            type(self.schema_version) is int
            and self.schema_version == 1
            and _choice(self.code, {"completed", "error", "timeout"})
            and all(type(value) is bool for value in flags)
            and _choice(
                self.sdk_unwind,
                {
                    "not_applicable",
                    "completed",
                    "error",
                    "cancelled",
                    "timeout",
                },
            )
            and _choice(
                self.stderr_validation,
                {
                    "passed",
                    "incomplete",
                    "limit",
                    "io_error",
                    "decode_error",
                    "forbidden",
                },
            )
        )
        if not valid:
            raise _invalid()
        completed = (
            all(flags)
            and self.sdk_unwind in {"not_applicable", "completed"}
            and self.stderr_validation == "passed"
        )
        if self.code == "completed" and not completed:
            raise _invalid()


class StartupDiagnosticError(AssertionError):
    def __init__(
        self,
        failure: FailureSnapshot | None,
        cleanup: CleanupSnapshot | None,
    ) -> None:
        if failure is not None and type(failure) is not FailureSnapshot:
            raise _invalid()
        if cleanup is not None and type(cleanup) is not CleanupSnapshot:
            raise _invalid()
        failure_data = (
            FailureSnapshot.from_dict(FailureSnapshot.to_dict(failure)).to_dict()
            if failure is not None
            else None
        )
        cleanup_data = (
            CleanupSnapshot.from_dict(CleanupSnapshot.to_dict(cleanup)).to_dict()
            if cleanup is not None
            else None
        )
        note = json.dumps(
            {"failure": failure_data, "cleanup": cleanup_data},
            sort_keys=True,
            separators=(",", ":"),
        )
        super().__init__("Picker startup diagnostics failed")
        self.failure = failure
        self.cleanup = cleanup
        self.add_note(note)


class _OwnedChild(Protocol):
    @property
    def returncode(self) -> int | None: ...

    async def wait(self) -> int: ...


class _InitializingTask(Protocol):
    def done(self) -> bool: ...
    def cancelled(self) -> bool: ...


@dataclasses.dataclass(repr=False)
class ExitObserver:
    task: asyncio.Task[int]

    def evidence(self) -> tuple[str, int | None]:
        if not self.task.done():
            return "exit_not_observed", None
        if self.task.cancelled():
            return "observer_error", None
        if self.task.exception() is not None:
            return "observer_error", None
        result = self.task.result()
        if type(result) is not int or not -_EXIT_LIMIT <= result <= _EXIT_LIMIT:
            return "observer_error", None
        return "exit_observed", result


@dataclasses.dataclass(repr=False)
class _Prompt:
    fd: int
    flags: int | None
    deadline: float
    active: bool = True
    registered: bool = False
    restore_attempted: bool = False
    count: int = 0
    raw: bytearray = dataclasses.field(default_factory=bytearray)
    code: str | None = None


class _Stderr:
    def __init__(self) -> None:
        self.count = 0
        self.eof = False
        self.secret = False
        self.traceback = False
        self.code: str | None = None
        self.tail: bytes | str = b""
        self.decoder: codecs.IncrementalDecoder | None = None

    def _scan(self, chunk: bytes | str) -> None:
        if isinstance(chunk, str):
            tail = cast("str", self.tail) + chunk
            self.secret |= "SECRET" in tail
            self.traceback |= "Traceback" in tail
        else:
            byte_tail = cast("bytes", self.tail) + chunk
            self.secret |= b"SECRET" in byte_tail
            self.traceback |= b"Traceback" in byte_tail
        self.tail = tail[-8:] if isinstance(chunk, str) else byte_tail[-8:]

    def feed(self, chunk: bytes) -> None:
        self.count = min(_OVERFLOW, self.count + len(chunk))
        if self.count > _LIMIT and self.code is None:
            self.code = "stderr_limit"
        if self.decoder is None:
            self._scan(chunk)
            return
        if self.code in {"stderr_decode", "stderr_io"}:
            return
        try:
            text = self.decoder.decode(chunk, final=not chunk)
            state = self.decoder.getstate()
            if len(state[0]) > _LIMIT:
                self.code = "stderr_limit"
                self.decoder = None
                self.tail = b""
                return
            self._scan(text)
        except BaseException as error:
            if not isinstance(error, Exception):
                raise
            self.code = "stderr_decode"
        if not chunk:
            self.eof = True

    def validation(self) -> str:
        if self.code is not None:
            return {
                "stderr_limit": "limit",
                "stderr_io": "io_error",
                "stderr_decode": "decode_error",
            }[self.code]
        if self.secret or self.traceback:
            return "forbidden"
        return "passed" if self.eof else "incomplete"


def _now() -> float:
    return time.monotonic()


class StartupDiagnostics:
    def __init__(self, transport: Transport) -> None:
        if not _choice(transport, {"sdk", "direct"}):
            raise _invalid()
        self._owner_loop = asyncio.get_running_loop()
        self._owner_thread = threading.get_ident()
        self.transport = transport
        self._failure: FailureSnapshot | None = None
        self._cleanup: CleanupSnapshot | None = None
        self._changed = asyncio.Event()
        self._stderr = _Stderr()
        self._drain: asyncio.Task[None] | None = None
        self._observer: ExitObserver | None = None
        self._phase: _Prompt | None = None
        self._read_fd: int | None = None
        self._writer: TextIO | None = None
        self._stderr_active = False
        self._stderr_done: asyncio.Future[None] | None = None
        self._resource_error = False
        self._owned_fd_error = False

    def _check_owner(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            raise _invalid() from None
        if loop is not self._owner_loop or threading.get_ident() != self._owner_thread:
            raise _invalid()

    @property
    def failure(self) -> FailureSnapshot | None:
        return self._failure

    @property
    def cleanup(self) -> CleanupSnapshot | None:
        return self._cleanup

    @property
    def stderr_secret_seen(self) -> bool:
        return self._stderr.secret

    @property
    def stderr_traceback_seen(self) -> bool:
        return self._stderr.traceback

    @property
    def stderr_eof(self) -> bool:
        return self._stderr.eof

    @property
    def stderr_validation(self) -> str:
        return self._stderr.validation()

    def wake(self) -> None:
        self._check_owner()
        self._changed.set()

    def bind_sdk_stderr(self) -> TextIO:
        self._check_owner()
        if self.transport != "sdk" or self._drain is not None:
            raise _invalid()
        read_fd, write_fd = os.pipe()
        try:
            writer = os.fdopen(write_fd, "w")
        except (OSError, ValueError):
            os.close(read_fd)
            os.close(write_fd)
            raise _invalid() from None
        self._read_fd, self._writer = read_fd, writer
        self._stderr.decoder = codecs.getincrementaldecoder(writer.encoding)("strict")
        self._stderr.tail = ""
        self._stderr_done = asyncio.get_running_loop().create_future()
        os.set_blocking(read_fd, False)
        self._stderr_active = True
        asyncio.get_running_loop().add_reader(read_fd, self._sdk_readable)
        self._drain = asyncio.create_task(self._sdk_drain())
        return writer

    def bind_direct_stderr(self, reader: asyncio.StreamReader) -> None:
        self._check_owner()
        if self.transport != "direct" or self._drain is not None:
            raise _invalid()
        self._drain = asyncio.create_task(self._direct_drain(reader))

    def observe_child(self, child: _OwnedChild) -> ExitObserver:
        self._check_owner()
        if self._observer is not None:
            raise _invalid()
        observer = ExitObserver(asyncio.create_task(child.wait()))
        observer.task.add_done_callback(lambda _: self._changed.set())
        self._observer = observer
        self._close_writer()
        return observer

    def _close_writer(self) -> None:
        writer, self._writer = self._writer, None
        if writer is not None:
            try:
                writer.close()
            except BaseException as error:
                if not isinstance(error, Exception):
                    raise
                self._resource_error = True
                self._owned_fd_error = True

    def _consume_stderr(self, chunk: bytes) -> None:
        try:
            self._stderr.feed(chunk)
        except BaseException as error:
            if not isinstance(error, Exception):
                raise
            self._stderr.code = "stderr_io"

    def _sdk_readable(self) -> None:
        self._check_owner()
        if not self._stderr_active or self._read_fd is None:
            return
        try:
            chunk = os.read(self._read_fd, _CHUNK)
        except BlockingIOError:
            return
        except BaseException as error:
            if not isinstance(error, Exception):
                raise
            self._stderr.code = "stderr_io"
            self._finish_sdk_read()
        else:
            self._consume_stderr(chunk)
            if not chunk:
                self._stderr.eof = True
                self._finish_sdk_read()
        self._changed.set()

    def _finish_sdk_read(self) -> None:
        self._revoke_stderr()
        if self._stderr_done is not None and not self._stderr_done.done():
            self._stderr_done.set_result(None)

    async def _sdk_drain(self) -> None:
        if self._stderr_done is not None:
            await self._stderr_done

    async def _direct_drain(self, reader: asyncio.StreamReader) -> None:
        try:
            while chunk := await reader.read(_CHUNK):
                self._consume_stderr(chunk)
                self._changed.set()
            self._stderr.eof = True
        except BaseException as error:
            if not isinstance(error, Exception):
                raise
            self._stderr.code = "stderr_io"
        finally:
            self._changed.set()

    def _revoke_stderr(self) -> None:
        self._check_owner()
        was_active, self._stderr_active = self._stderr_active, False
        if was_active and self._read_fd is not None:
            try:
                asyncio.get_running_loop().remove_reader(self._read_fd)
            except BaseException as error:
                if not isinstance(error, Exception):
                    raise
                self._resource_error = True

    def revoke_prompt(self) -> None:
        self._check_owner()
        record, self._phase = self._phase, None
        if record is None or not record.active:
            return
        record.active = False
        record.raw.clear()
        if record.registered:
            record.registered = False
            try:
                asyncio.get_running_loop().remove_reader(record.fd)
            except BaseException as error:
                if not isinstance(error, Exception):
                    raise
                self._resource_error = True
        if record.flags is not None and not record.restore_attempted:
            record.restore_attempted = True
            try:
                fcntl.fcntl(record.fd, fcntl.F_SETFL, record.flags)
            except BaseException as error:
                if not isinstance(error, Exception):
                    raise
                self._resource_error = True

    def _read_prompt(self, record: _Prompt) -> None:
        self._check_owner()
        if self._phase is not record or not record.active:
            return
        if _now() >= record.deadline:
            record.code = "deadline"
            self._changed.set()
            return
        try:
            chunk = os.read(record.fd, _CHUNK)
        except BlockingIOError:
            return
        except BaseException as error:
            if not isinstance(error, Exception):
                raise
            record.code = "pty_io"
        else:
            record.count = min(_OVERFLOW, record.count + len(chunk))
            if not chunk:
                record.code = "pty_eof"
            elif record.count > _LIMIT:
                record.code = "prompt_limit"
            else:
                record.raw.extend(chunk)
        self._changed.set()

    def _freeze(
        self,
        phase: Phase,
        code: str,
        record: _Prompt,
        observer: ExitObserver,
        initializing: _InitializingTask | None,
    ) -> None:
        if self.failure is not None:
            return
        state, exit_code = observer.evidence()
        init = "not_applicable"
        if self.transport == "sdk" and initializing is not None:
            init = "pending"
            if initializing.done():
                init = "cancelled" if initializing.cancelled() else "finished"
        self._failure = FailureSnapshot(
            1,
            self.transport,
            phase,
            code,
            record.count,
            self._stderr.count,
            self._stderr.eof,
            self._stderr.secret,
            self._stderr.traceback,
            state,
            exit_code,
            init,
        )

    def raise_if_failed(self) -> None:
        if self.failure is not None or (
            self.cleanup is not None and self.cleanup.code != "completed"
        ):
            raise StartupDiagnosticError(self.failure, self.cleanup) from None

    def _validate_unwind(self, sdk_unwind: SdkUnwind) -> None:
        if not _choice(
            sdk_unwind,
            {
                "not_applicable",
                "completed",
                "error",
                "cancelled",
                "timeout",
            },
        ) or (self.transport == "direct" and sdk_unwind != "not_applicable"):
            raise _invalid()

    async def close(self, sdk_unwind: SdkUnwind) -> CleanupSnapshot:
        self._check_owner()
        self.revoke_prompt()
        if self.cleanup is not None:
            return self.cleanup
        self._validate_unwind(sdk_unwind)
        self._close_writer()
        deadline = _now() + _CLOSE_SECONDS
        tasks: set[asyncio.Task[object]] = set()
        if self._drain is not None:
            tasks.add(cast("asyncio.Task[object]", self._drain))
        if self._observer is not None:
            tasks.add(cast("asyncio.Task[object]", self._observer.task))
        timed_out = False
        interrupted = False
        try:
            if tasks:
                _, pending = await asyncio.wait(
                    tasks, timeout=max(0, deadline - _now())
                )
                timed_out = bool(pending)
        except asyncio.CancelledError:
            interrupted = True
        finally:
            self._revoke_stderr()
            for task in tasks:
                if not task.done():
                    task.cancel()
            self._close_read_fd()
        stderr_joined = self._drain is not None and self._drain.done()
        exit_joined = self._observer is not None and self._observer.task.done()
        self._collect_task_errors()
        validation = self._stderr.validation()
        code = "timeout" if timed_out else "completed"
        if interrupted:
            code = "error"
        if not timed_out and (
            self._resource_error
            or not stderr_joined
            or not exit_joined
            or validation != "passed"
            or sdk_unwind not in {"completed", "not_applicable"}
        ):
            code = "error"
        self._cleanup = CleanupSnapshot(
            1,
            code,
            self._phase is None and not self._resource_error,
            stderr_joined,
            exit_joined,
            self._read_fd is None and self._writer is None and not self._owned_fd_error,
            sdk_unwind,
            validation,
        )
        return self._cleanup

    def _collect_task_errors(self) -> None:
        if (
            self._observer is not None
            and self._observer.evidence()[0] == "observer_error"
        ):
            self._resource_error = True
        if (
            self._drain is not None
            and self._drain.done()
            and not self._drain.cancelled()
            and self._drain.exception() is not None
        ):
            self._stderr.code = "stderr_io"

    def _close_read_fd(self) -> None:
        fd, self._read_fd = self._read_fd, None
        if fd is not None:
            try:
                os.close(fd)
            except BaseException as error:
                if not isinstance(error, Exception):
                    raise
                self._resource_error = True
                self._owned_fd_error = True

    def _failure_code(
        self,
        record: _Prompt,
        observer: ExitObserver,
        initializing: _InitializingTask | None,
    ) -> str | None:
        if _now() >= record.deadline:
            return "deadline"
        state, _ = observer.evidence()
        if state == "observer_error":
            return "observer_error"
        if state == "exit_observed":
            return "child_exit"
        if initializing is not None and initializing.done():
            return "initialize_early"
        code = self._stderr.code or record.code
        if self._stderr.secret or self._stderr.traceback:
            code = code or "stderr_forbidden"
        return code

    def _prompt_step(
        self,
        record: _Prompt,
        phase: Phase,
        observer: ExitObserver,
        initializing: _InitializingTask | None,
    ) -> bytes | None:
        code = self._failure_code(record, observer, initializing)
        reply, protocol_error = _reply(record.raw, phase)
        code = code or protocol_error
        if reply is not None and code is None:
            code = self._failure_code(record, observer, initializing)
        if code is not None:
            self._freeze(phase, code, record, observer, initializing)
            raise StartupDiagnosticError(self.failure, self.cleanup)
        return reply

    async def wait_prompt(
        self,
        master_fd: int,
        phase: Phase,
        child_exit_observer: ExitObserver,
        initializing_task: _InitializingTask | None = None,
    ) -> bytes:
        self._check_owner()
        if type(master_fd) is not int or not _choice(
            phase, {"APP", "WINDOW", "CONFIRM"}
        ):
            raise _invalid()
        if self._phase is not None or self._observer is not child_exit_observer:
            raise _invalid()
        record = _Prompt(master_fd, None, _now() + _PROMPT_SECONDS)
        self._phase = record
        try:
            record.flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
            os.set_blocking(master_fd, False)
            asyncio.get_running_loop().add_reader(master_fd, self._read_prompt, record)
            record.registered = True
            while record.active:
                self._changed.clear()
                reply = self._prompt_step(
                    record, phase, child_exit_observer, initializing_task
                )
                if reply is not None:
                    return reply
                try:
                    await asyncio.wait_for(
                        self._changed.wait(),
                        max(0, record.deadline - _now()),
                    )
                except TimeoutError:
                    continue
        except asyncio.CancelledError:
            self._freeze(
                phase, "cancelled", record, child_exit_observer, initializing_task
            )
            raise
        except BaseException as error:
            if not isinstance(error, Exception) or isinstance(
                error, StartupDiagnosticError
            ):
                raise
            self._freeze(
                phase, "pty_io", record, child_exit_observer, initializing_task
            )
            raise StartupDiagnosticError(self.failure, self.cleanup) from None
        finally:
            if self._phase is record:
                self.revoke_prompt()
        raise StartupDiagnosticError(self.failure, self.cleanup)


def _reply(raw: bytearray, phase: Phase) -> tuple[bytes | None, str | None]:
    if b"\x1b" in raw:
        return None, "prompt_ansi"
    if not raw.endswith(b"> "):
        return None, None
    if phase in {"APP", "WINDOW"}:
        if ("Reply " + phase + " N").encode() not in raw:
            return None, "phase_guard"
        return (phase + " 0\n").encode(), None
    match = re.search(rb"CONFIRM ([0-9a-f-]{36})", raw)
    if match is None:
        return None, "challenge_guard"
    return match.group(0) + b"\n", None


async def await_prompt(
    master_fd: int,
    phase: Phase,
    child_exit_observer: ExitObserver,
    diagnostics: StartupDiagnostics,
    initializing_task: _InitializingTask | None = None,
) -> bytes:
    return await diagnostics.wait_prompt(
        master_fd,
        phase,
        child_exit_observer,
        initializing_task,
    )
