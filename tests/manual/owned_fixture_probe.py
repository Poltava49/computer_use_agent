# Copyright 2026 Computer Use Agent contributors

"""Development-only bounded supervisor for fixed owned console fixtures."""

from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
from dataclasses import MISSING, dataclass, fields
from pathlib import Path
from typing import TYPE_CHECKING, Never, Protocol, cast

if TYPE_CHECKING:
    # Annotation only; no runtime subprocess import here.
    import subprocess  # nosec B404

_ERROR = "Invalid probe evidence"
_LIMIT = 1024
_BATCH_SECONDS = 30.0
_GRACE_SECONDS = 2.0
_CHILDREN = 2
_ARGC = 3
_STATUSES = frozenset({"passed", "failed", "unavailable"})
_STAGES = frozenset({"compile_only", "build_sign", "runtime_observations"})
_REASONS = frozenset(
    {
        "none",
        "input",
        "toolchain",
        "signing",
        "api",
        "identity",
        "event",
        "deadline",
        "protocol",
        "ownership",
        "cleanup_unknown",
    }
)
_NATIVE_REASONS = _REASONS - {"toolchain", "signing"}
_ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C", "TZ": "UTC"}


def _invalid() -> Never:
    raise ValueError(_ERROR) from None


def _enum(value: object, allowed: frozenset[str]) -> bool:
    return type(value) is str and value in allowed


class _Strict:
    __slots__ = ()

    def __init__(self, *args: object, **kwargs: object) -> None:
        declarations = fields(self)  # type: ignore[arg-type]
        names = tuple(field.name for field in declarations)
        if (
            len(args) > len(names)
            or any(type(key) is not str for key in kwargs)
            or set(kwargs) - set(names)
        ):
            _invalid()
        values = dict(kwargs)
        for name, value in zip(names, args, strict=False):
            if name in values:
                _invalid()
            values[name] = value
        for field in declarations:
            if field.name not in values:
                if field.default is MISSING:
                    _invalid()
                values[field.name] = field.default
            object.__setattr__(self, field.name, values[field.name])
        self._validate()

    def _validate(self) -> None:
        raise NotImplementedError

    def __repr__(self) -> str:
        return "<private probe evidence>"

    def to_dict(self) -> dict[str, object]:
        result: dict[str, object] = {}
        for field in fields(self):  # type: ignore[arg-type]
            value = getattr(self, field.name)
            result[field.name] = (
                value.to_dict() if type(value) is ProbeReceipt else value
            )
        return result


@dataclass(frozen=True, repr=False, init=False)
class ProbeReceipt(_Strict):
    schema_version: int
    stage: str
    status: str
    reason: str
    self_case_passed: bool
    other_build_case_passed: bool
    same_build_case_passed: bool
    children_spawned: int
    children_reaped: int
    active_children: int
    intentional_execs: int
    all_owned_rights_closed: bool
    cleanup_unknown: bool
    native_bridge_proof: bool

    def _validate(self) -> None:
        bools = (
            self.self_case_passed,
            self.other_build_case_passed,
            self.same_build_case_passed,
            self.all_owned_rights_closed,
            self.cleanup_unknown,
            self.native_bridge_proof,
        )
        counts = (
            self.children_spawned,
            self.children_reaped,
            self.active_children,
            self.intentional_execs,
        )
        if (
            type(self.schema_version) is not int
            or self.schema_version != 1
            or type(self.stage) is not str
            or self.stage != "runtime_observations"
            or not _enum(self.status, _STATUSES)
            or not _enum(self.reason, _NATIVE_REASONS)
        ):
            _invalid()
        if (
            any(type(value) is not bool for value in bools)
            or self.native_bridge_proof
            or any(
                type(value) is not int or not 0 <= value <= _CHILDREN
                for value in counts
            )
        ):
            _invalid()
        if (
            self.children_reaped > self.children_spawned
            or self.active_children != self.children_spawned - self.children_reaped
            or self.active_children > 1
            or self.intentional_execs > self.children_spawned
        ):
            _invalid()
        if (
            self.other_build_case_passed
            and (
                not self.self_case_passed
                or self.children_reaped < 1
                or self.intentional_execs < 1
            )
        ) or (
            self.same_build_case_passed
            and (
                not self.other_build_case_passed
                or self.children_reaped != _CHILDREN
                or self.intentional_execs != _CHILDREN
            )
        ):
            _invalid()
        if (self.children_spawned and not self.self_case_passed) or (
            self.children_spawned == _CHILDREN and not self.other_build_case_passed
        ):
            _invalid()
        self._validate_outcome(bools, counts)

    def _validate_outcome(
        self, bools: tuple[bool, ...], counts: tuple[int, ...]
    ) -> None:
        if self.cleanup_unknown:
            if self.status != "failed" or self.reason != "cleanup_unknown":
                _invalid()
        elif (
            self.reason == "cleanup_unknown"
            or self.active_children
            or not self.all_owned_rights_closed
        ):
            _invalid()
        if self.status == "passed":
            if (
                self.reason != "none"
                or not all(bools[:4])
                or self.cleanup_unknown
                or counts != (_CHILDREN, _CHILDREN, 0, _CHILDREN)
            ):
                _invalid()
        elif self.reason == "none":
            _invalid()
        if self.status == "unavailable" and (
            self.reason != "api"
            or any(bools[:3])
            or any(counts)
            or not self.all_owned_rights_closed
            or self.cleanup_unknown
        ):
            _invalid()

    @classmethod
    def from_dict(cls, value: object) -> ProbeReceipt:
        if type(value) is not dict or any(type(key) is not str for key in value):
            _invalid()
        return cls(**value)


@dataclass(frozen=True, repr=False, init=False)
class HarnessResult(_Strict):
    schema_version: int
    stage: str
    status: str
    reason: str
    native_receipt: ProbeReceipt | None
    cleanup_unknown: bool

    def _validate(self) -> None:
        if (
            type(self.schema_version) is not int
            or self.schema_version != 1
            or not _enum(self.stage, _STAGES)
            or not _enum(self.status, _STATUSES)
            or not _enum(self.reason, _REASONS)
            or type(self.cleanup_unknown) is not bool
            or (
                self.native_receipt is not None
                and type(self.native_receipt) is not ProbeReceipt
            )
        ):
            _invalid()
        receipt = self.native_receipt
        if (self.status == "passed") != (self.reason == "none"):
            _invalid()
        if self.stage != "runtime_observations":
            if receipt is not None or self.cleanup_unknown:
                _invalid()
        elif self.status == "passed" and (
            receipt is None or receipt.status != "passed" or self.cleanup_unknown
        ):
            _invalid()
        if self.cleanup_unknown and (
            self.status != "failed" or self.reason != "cleanup_unknown"
        ):
            _invalid()
        if receipt is not None and receipt.cleanup_unknown and not self.cleanup_unknown:
            _invalid()
        if self.status == "unavailable" and (
            self.cleanup_unknown
            or (receipt is not None and receipt.status != "unavailable")
        ):
            _invalid()

    @classmethod
    def from_dict(cls, value: object) -> HarnessResult:
        if type(value) is not dict or any(type(key) is not str for key in value):
            _invalid()
        copied = dict(value)
        if type(copied.get("native_receipt")) is dict:
            copied["native_receipt"] = ProbeReceipt.from_dict(copied["native_receipt"])
        return cls(**copied)


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            _invalid()
        result[key] = value
    return result


def _constant(value: str) -> Never:
    _invalid()


def _decode(payload: bytes) -> object:
    try:
        return json.loads(
            payload.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant
        )
    except (ValueError, UnicodeError, RecursionError):
        return None


def parse_native_receipt(payload: object) -> ProbeReceipt:
    if (
        type(payload) is not bytes
        or not 1 <= len(payload) <= _LIMIT
        or not payload.endswith(b"\n")
        or payload.count(b"\n") != 1
        or payload.startswith(b"\xef\xbb\xbf")
    ):
        _invalid()
    return ProbeReceipt.from_dict(_decode(payload))


@dataclass(frozen=True, repr=False, init=False)
class Observation(_Strict):
    stdout: bytes = b""
    stderr: bytes = b""
    stdout_eof: bool = False
    stderr_eof: bool = False
    exited: bool = False

    def _validate(self) -> None:
        if (
            type(self.stdout) is not bytes
            or type(self.stderr) is not bytes
            or any(
                type(value) is not bool
                for value in (self.stdout_eof, self.stderr_eof, self.exited)
            )
        ):
            _invalid()


class OwnedRunner(Protocol):
    def start(self) -> None: ...
    def observe(self, remaining: float) -> Observation: ...
    def term_group(self) -> None: ...
    def kill_group(self) -> None: ...
    def wait(self) -> int: ...
    def close(self) -> None: ...


class Runtime(Protocol):
    def admit(self) -> bool: ...
    def reserve(self) -> OwnedRunner: ...
    def now(self) -> float: ...
    def grace(self, seconds: float) -> None: ...


def _result(
    status: str,
    reason: str,
    receipt: ProbeReceipt | None = None,
    *,
    unknown: bool = False,
) -> HarnessResult:
    return HarnessResult(
        1,
        "runtime_observations",
        status,
        "cleanup_unknown" if unknown else reason,
        receipt,
        unknown,
    )


def _cleanup(runner: OwnedRunner, runtime: Runtime) -> bool:
    clean = True
    for operation in (
        runner.term_group,
        lambda: runtime.grace(_GRACE_SECONDS),
        runner.kill_group,
    ):
        try:
            operation()
        except BaseException:  # noqa: BLE001
            # Cleanup must still attempt KILL after TERM/clock/interruption error.
            clean = False
    return clean


def _capture(
    runner: OwnedRunner, runtime: Runtime, deadline: float
) -> ProbeReceipt | None:
    output = bytearray()
    stdout_eof = stderr_eof = exited = False
    while True:
        now = runtime.now()
        if type(now) not in {int, float} or not math.isfinite(now) or now >= deadline:
            return None
        event = runner.observe(deadline - now)
        after = runtime.now()
        if (
            type(after) not in {int, float}
            or not math.isfinite(after)
            or after < now
            or after >= deadline
        ):
            return None
        if (
            type(event) is not Observation
            or event.stderr
            or len(output) + len(event.stdout) > _LIMIT
            or (stdout_eof and event.stdout)
        ):
            return None
        output.extend(event.stdout)
        stdout_eof |= event.stdout_eof
        stderr_eof |= event.stderr_eof
        exited |= event.exited
        if stdout_eof and stderr_eof and exited:
            return parse_native_receipt(bytes(output))


@dataclass(repr=False)
class _Supervision:
    runner: OwnedRunner | None = None
    receipt: ProbeReceipt | None = None
    waited: bool = False


def _supervise(runtime: Runtime, state: _Supervision) -> HarnessResult:
    if runtime.admit() is not True:
        return _result("unavailable", "ownership")
    start = runtime.now()
    if type(start) not in {int, float} or not math.isfinite(start):
        return _result("unavailable", "ownership")
    runner = runtime.reserve()
    state.runner = runner
    runner.start()
    receipt = _capture(runner, runtime, start + _BATCH_SECONDS)
    state.receipt = receipt
    if receipt is None or receipt.status != "passed":
        clean = _cleanup(runner, runtime)
        state.waited = True
        code = runner.wait()
        if receipt is None:
            return _result("failed", "protocol", unknown=True)
        expected = 1 if receipt.status == "failed" else 2
        matches = type(code) is int and code == expected
        unknown = receipt.cleanup_unknown or not clean
        return _result(
            receipt.status if matches and not unknown else "failed",
            receipt.reason if matches else "protocol",
            receipt,
            unknown=unknown,
        )
    state.waited = True
    code = runner.wait()
    if type(code) is not int or code != 0:
        return _result("failed", "protocol", receipt)
    return _result("passed", "none", receipt)


def supervise(runtime: Runtime) -> HarnessResult:
    state = _Supervision()
    try:
        result = _supervise(runtime, state)
    except BaseException:  # noqa: BLE001
        # All public evidence is closed; never retain raw tool/native exceptions.
        runner = state.runner
        if runner is None:
            result = _result("unavailable", "ownership")
        else:
            if not state.waited:
                _cleanup(runner, runtime)
                state.waited = True
                try:
                    runner.wait()
                except BaseException:  # noqa: BLE001
                    # The unknown envelope records failure; never retry a reap.
                    result = _result("failed", "protocol", state.receipt, unknown=True)
            result = _result("failed", "protocol", state.receipt, unknown=True)
    runner = state.runner
    if runner is not None:
        try:
            runner.close()
        except BaseException:  # noqa: BLE001
            # A close failure is observed, not silently reported as clean.
            result = _result("failed", "protocol", state.receipt, unknown=True)
    return result


def _admitted_main() -> bool:
    main = sys.modules.get("__main__")
    return (
        sys.flags.isolated == 1
        and threading.current_thread() is threading.main_thread()
        and main is not None
        and getattr(main, "__file__", None) == __file__
    )


def _artifact_root(value: object) -> Path | None:
    if type(value) is not str or "\0" in value:
        return None
    try:
        root = Path(value)
        if (
            len(value.encode("utf-8")) > _LIMIT
            or not root.is_absolute()
            or root.is_symlink()
            or not root.is_dir()
            or root.resolve() != root
        ):
            return None
        info = root.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            return None
        for name in ("R", "A", "B", "A-copy", "sigchld_guard.dylib"):
            artifact = root / name
            if artifact.is_symlink() or not artifact.is_file():
                return None
    except (OSError, ValueError):
        return None
    return root


def _reject_event_error(flags: int, error_flag: int) -> None:
    if flags & error_flag:
        _invalid()


class _SystemRunner:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._process: subprocess.Popen[bytes] | None = None
        self._queue: object | None = None
        self._registered = False
        self._wait_started = False
        self._reaped = False

    def start(self) -> None:
        if sys.platform != "darwin":
            _invalid()
        # Only the owned fixed runner can be started by this adapter.
        import subprocess  # noqa: PLC0415 # nosec B404

        # Only the fixed artifact name in the validated owned root; no shell.
        self._process = subprocess.Popen(  # noqa: S603 # nosec B603
            [str(self._root / "R"), "runtime_observations", str(self._root)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(_ENV),
            start_new_session=True,
            close_fds=True,
        )

    def observe(self, remaining: float) -> Observation:
        if sys.platform == "darwin":
            import select  # noqa: PLC0415

            process = self._process
            if process is None or process.stdout is None or process.stderr is None:
                _invalid()
            self._arm()
            queue = cast("select.kqueue", self._queue)
            stdout, stderr = b"", b""
            out_eof = err_eof = exited = False
            for event in queue.control(None, 3, remaining):
                _reject_event_error(event.flags, select.KQ_EV_ERROR)
                if event.filter == select.KQ_FILTER_PROC:
                    if (
                        event.ident != process.pid
                        or not event.fflags & select.KQ_NOTE_EXIT
                    ):
                        _invalid()
                    exited = True
                elif event.filter == select.KQ_FILTER_READ:
                    if event.ident == process.stdout.fileno():
                        stdout = os.read(event.ident, _LIMIT + 1)
                        out_eof = not stdout
                        eof = out_eof
                    elif event.ident == process.stderr.fileno():
                        stderr = os.read(event.ident, 1)
                        err_eof = not stderr
                        eof = err_eof
                    else:
                        _invalid()
                    if eof:
                        queue.control(
                            [
                                select.kevent(
                                    event.ident,
                                    filter=select.KQ_FILTER_READ,
                                    flags=select.KQ_EV_DELETE,
                                )
                            ],
                            0,
                            0,
                        )
            return Observation(stdout, stderr, out_eof, err_eof, exited)
        _invalid()

    def _arm(self) -> None:
        if sys.platform != "darwin":
            _invalid()
        import select  # noqa: PLC0415

        process = self._process
        if process is None or process.stdout is None or process.stderr is None:
            _invalid()
        if not self._registered:
            queue = select.kqueue()
            self._queue = queue
            for pipe in (process.stdout, process.stderr):
                os.set_blocking(pipe.fileno(), False)
            changes = [
                select.kevent(
                    process.pid,
                    filter=select.KQ_FILTER_PROC,
                    flags=select.KQ_EV_ADD,
                    fflags=select.KQ_NOTE_EXIT,
                )
            ]
            changes.extend(
                select.kevent(
                    pipe.fileno(), filter=select.KQ_FILTER_READ, flags=select.KQ_EV_ADD
                )
                for pipe in (process.stdout, process.stderr)
            )
            queue.control(changes, 0, 0)
            self._registered = True

    def _signal(self, number: int) -> None:
        if self._process is None or self._wait_started:
            _invalid()
        try:
            os.killpg(self._process.pid, number)
        except ProcessLookupError:
            # ESRCH is an observation, never a proof that fixture children reaped.
            return

    def term_group(self) -> None:
        import signal  # noqa: PLC0415

        self._signal(signal.SIGTERM)

    def kill_group(self) -> None:
        import signal  # noqa: PLC0415

        self._signal(signal.SIGKILL)

    def wait(self) -> int:
        if self._process is None or self._wait_started:
            _invalid()
        self._wait_started = True
        code = self._process.wait()
        self._reaped = True
        return code

    def close(self) -> None:
        resources: list[object] = []
        if self._process is not None:
            resources.extend(
                pipe
                for pipe in (self._process.stdout, self._process.stderr)
                if pipe is not None
            )
        if self._queue is not None:
            resources.append(self._queue)
        failed = False
        for resource in resources:
            try:
                resource.close()  # type: ignore[attr-defined]
            except BaseException:  # noqa: BLE001
                failed = True
        if failed:
            _invalid()


class _SystemRuntime:
    def __init__(self, root: Path) -> None:
        self._root = root

    def admit(self) -> bool:
        if not _admitted_main() or sys.platform != "darwin":
            return False
        import ctypes  # noqa: PLC0415

        library = ctypes.CDLL(str(self._root / "sigchld_guard.dylib"))
        reset = library.cua_probe_reset_sigchld
        reset.argtypes = []
        reset.restype = ctypes.c_int
        value = reset()
        return type(value) is int and value == 0

    def reserve(self) -> OwnedRunner:
        return _SystemRunner(self._root)

    def now(self) -> float:
        return time.monotonic()

    def grace(self, seconds: float) -> None:
        time.sleep(seconds)


def main() -> None:
    result = _result("failed", "input")
    if len(sys.argv) == _ARGC and sys.argv[1] == "runtime_observations":
        if not _admitted_main():
            result = _result("unavailable", "ownership")
        else:
            root = _artifact_root(sys.argv[2])
            if root is not None:
                result = supervise(_SystemRuntime(root))
    sys.stdout.write(json.dumps(result.to_dict(), separators=(",", ":")) + "\n")
    raise SystemExit(
        0 if result.status == "passed" else 1 if result.status == "failed" else 2
    )


if __name__ == "__main__":
    main()
