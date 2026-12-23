# Copyright 2026 Computer Use Agent contributors

import json
import os
import runpy
import signal
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

import pytest

_SCRIPT = Path(__file__).parents[1] / "manual" / "owned_fixture_probe.py"
_UNAVAILABLE_EXIT = 2


def api() -> dict[str, Any]:
    return runpy.run_path(str(_SCRIPT))


def passed() -> dict[str, object]:
    return {
        "schema_version": 1,
        "stage": "runtime_observations",
        "status": "passed",
        "reason": "none",
        "self_case_passed": True,
        "other_build_case_passed": True,
        "same_build_case_passed": True,
        "children_spawned": 2,
        "children_reaped": 2,
        "active_children": 0,
        "intentional_execs": 2,
        "all_owned_rights_closed": True,
        "cleanup_unknown": False,
        "native_bridge_proof": False,
    }


def wire(value: object) -> bytes:
    return (json.dumps(value, separators=(",", ":")) + "\n").encode()


def test_receipt_roundtrip_fresh_and_immutable() -> None:
    module = api()
    result = module["parse_native_receipt"](wire(passed()))
    assert result.to_dict() == passed()
    first = result.to_dict()
    first["status"] = "failed"
    assert result.to_dict() == passed()
    with pytest.raises(AttributeError):
        result.status = "failed"


@pytest.mark.parametrize(
    "change",
    [
        {"schema_version": True},
        {"children_spawned": True},
        {"children_spawned": 2.0},
        {"children_reaped": 3},
        {"intentional_execs": 3},
        {"native_bridge_proof": True},
        {"all_owned_rights_closed": False},
        {"active_children": 1},
        {"reason": "private-marker"},
        {"stage": "compile_only"},
        {"status": "unavailable", "reason": "api"},
        {"status": "failed", "reason": "none"},
        {"self_case_passed": False},
        {"other_build_case_passed": False},
        {"extra-private-marker": 0},
    ],
)
def test_receipt_rejects_cross_field_and_shape_errors(
    change: dict[str, object],
) -> None:
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        api()["parse_native_receipt"](wire(passed() | change))


@pytest.mark.parametrize(
    "payload",
    [
        b"{}\n",
        b"\xef\xbb\xbf{}\n",
        b"{}",
        b"{}\n\n",
        b"\xff\n",
        b'{"schema_version":1,"schema_version":1}\n',
        b'{"schema_version":NaN}\n',
        b'{"schema_version":Infinity}\n',
        b"x" * 1025,
    ],
)
def test_untrusted_json_bounds_and_constants(payload: bytes) -> None:
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        api()["parse_native_receipt"](payload)


def test_known_late_cleanup_failure_preserves_completed_cases() -> None:
    receipt = passed() | {
        "status": "failed",
        "reason": "cleanup_unknown",
        "cleanup_unknown": True,
        "all_owned_rights_closed": False,
    }
    assert api()["parse_native_receipt"](wire(receipt)).to_dict() == receipt


class FakeRunner:
    def __init__(
        self, module: dict[str, Any], events: list[object], code: int = 0
    ) -> None:
        self.module, self.events, self.code = module, list(events), code
        self.log: list[object] = []
        self.time = 0.0

    def start(self) -> None:
        self.log.append("spawn")

    def observe(self, remaining: float) -> object:
        self.log.append("observe")
        if not self.events:
            self.time += remaining
            return self.module["Observation"]()
        event = self.events.pop(0)
        if isinstance(event, BaseException):
            raise event
        return event

    def term_group(self) -> None:
        self.log.append("term")

    def kill_group(self) -> None:
        self.log.append("kill")

    def wait(self) -> int:
        self.log.append("wait")
        return self.code

    def close(self) -> None:
        self.log.append("close")


class FakeRuntime:
    def __init__(self, runner: FakeRunner, *, admitted: bool = True) -> None:
        self.runner, self.admitted = runner, admitted
        self.log = runner.log

    def admit(self) -> bool:
        self.log.append("admit")
        return self.admitted

    def reserve(self) -> object:
        self.log.append("reserve")
        return self.runner

    def now(self) -> float:
        return self.runner.time

    def grace(self, seconds: float) -> None:
        self.log.append(("grace", seconds))
        self.runner.time += seconds


def test_success_never_reaps_before_receipt_eof_and_exit_note() -> None:
    module = api()
    observe = module["Observation"]
    runner = FakeRunner(
        module,
        [
            observe(stdout=wire(passed())),
            observe(exited=True),
            observe(stdout_eof=True, stderr_eof=True),
        ],
    )
    result = module["supervise"](FakeRuntime(runner))
    assert result.to_dict()["status"] == "passed"
    assert runner.log == [
        "admit",
        "reserve",
        "spawn",
        "observe",
        "observe",
        "observe",
        "wait",
        "close",
    ]


@pytest.mark.parametrize(
    "event", ["timeout", "registration", "bad_output", "stderr", "cancel"]
)
def test_failure_group_signals_precede_single_wait_and_unknown_is_honest(
    event: str,
) -> None:
    module = api()
    observe = module["Observation"]
    events: dict[str, list[object]] = {
        "timeout": [],
        "registration": [OSError("private-marker")],
        "bad_output": [observe(stdout=b"x" * 1025, exited=True)],
        "stderr": [observe(stderr=b"private-marker", exited=True)],
        "cancel": [KeyboardInterrupt("private-marker")],
    }
    runner = FakeRunner(module, events[event])
    result = module["supervise"](FakeRuntime(runner)).to_dict()
    assert result["status"] == "failed"
    assert result["cleanup_unknown"] is True
    assert result["native_receipt"] is None
    assert runner.log[-5:] == ["term", ("grace", 2.0), "kill", "wait", "close"]
    assert runner.log.count("wait") == 1
    assert "private-marker" not in repr(result)


def test_shim_admission_failure_never_spawns_or_signals() -> None:
    module = api()
    runner = FakeRunner(module, [])
    result = module["supervise"](FakeRuntime(runner, admitted=False)).to_dict()
    assert result["status"] == "unavailable"
    assert result["cleanup_unknown"] is False
    assert result["native_receipt"] is None
    assert runner.log == ["admit"]


def test_exit_code_mismatch_never_becomes_passed() -> None:
    module = api()
    runner = FakeRunner(
        module,
        [
            module["Observation"](
                stdout=wire(passed()), stdout_eof=True, stderr_eof=True, exited=True
            )
        ],
        1,
    )
    result = module["supervise"](FakeRuntime(runner)).to_dict()
    assert result["status"] == "failed"
    assert result["native_receipt"] == passed()
    assert result["cleanup_unknown"] is False
    assert runner.log.count("wait") == 1


def test_failed_wait_or_pipe_close_cannot_claim_known_cleanup() -> None:
    for operation in ("wait", "close"):
        module = api()
        runner = FakeRunner(
            module,
            [
                module["Observation"](
                    stdout=wire(passed()), stdout_eof=True, stderr_eof=True, exited=True
                )
            ],
        )

        def fail() -> None:
            message = "private-marker"
            raise OSError(message)

        setattr(runner, operation, fail)
        result = module["supervise"](FakeRuntime(runner)).to_dict()
        assert result["status"] == "failed"
        assert result["cleanup_unknown"] is True
        assert result["native_receipt"] == passed()


def test_late_passed_output_after_watchdog_does_not_restore_success() -> None:
    module = api()
    runner = FakeRunner(module, [])

    def late(remaining: float) -> object:
        runner.time += remaining
        return module["Observation"](
            stdout=wire(passed()), stdout_eof=True, stderr_eof=True, exited=True
        )

    runner.observe = late  # type: ignore[method-assign]
    result = module["supervise"](FakeRuntime(runner)).to_dict()
    assert result["status"] == "failed"
    assert result["cleanup_unknown"] is True
    assert runner.log[-5:] == ["term", ("grace", 2.0), "kill", "wait", "close"]


def test_unavailable_envelope_cannot_erase_completed_native_observations() -> None:
    module = api()
    receipt = module["ProbeReceipt"].from_dict(passed())
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        module["HarnessResult"](
            1,
            "runtime_observations",
            "unavailable",
            "api",
            receipt,
            cleanup_unknown=False,
        )


@pytest.mark.parametrize("field", list(passed()))
def test_direct_constructor_and_from_dict_reject_missing_fields(field: str) -> None:
    module = api()
    value = passed()
    del value[field]
    builds: tuple[Callable[[], object], ...] = (
        lambda: module["ProbeReceipt"](**value),
        lambda: module["ProbeReceipt"].from_dict(value),
    )
    for build in builds:
        with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
            build()


def test_unavailable_native_receipt_is_only_pre_observation() -> None:
    module = api()
    value = passed() | {
        "status": "unavailable",
        "reason": "api",
        "self_case_passed": False,
        "other_build_case_passed": False,
        "same_build_case_passed": False,
        "children_spawned": 0,
        "children_reaped": 0,
        "intentional_execs": 0,
    }
    assert module["parse_native_receipt"](wire(value)).to_dict() == value
    value["self_case_passed"] = True
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        module["parse_native_receipt"](wire(value))


def test_native_input_types_do_not_invoke_hostile_methods() -> None:
    module = api()

    class Hostile:
        def __eq__(self, other: object) -> bool:
            message = "private-marker"
            raise RuntimeError(message)

        __hash__ = None  # type: ignore[assignment]

    for field in passed():
        value = passed() | {field: Hostile()}
        with pytest.raises(ValueError, match=r"^Invalid probe evidence$") as error:
            module["ProbeReceipt"].from_dict(value)
        assert error.value.__context__ is None


@pytest.mark.parametrize("code", [-1, 3, True, 0.0])
def test_closed_exit_codes_reject_signals_unknown_and_coercion(code: int) -> None:
    module = api()
    runner = FakeRunner(
        module,
        [
            module["Observation"](
                stdout=wire(passed()), stdout_eof=True, stderr_eof=True, exited=True
            )
        ],
        code,
    )
    assert module["supervise"](FakeRuntime(runner)).status == "failed"


def test_term_error_still_attempts_kill_before_wait() -> None:
    module = api()
    runner = FakeRunner(module, [])

    def term() -> None:
        runner.log.append("term")
        message = "private-marker"
        raise ProcessLookupError(message)

    runner.term_group = term  # type: ignore[method-assign]
    result = module["supervise"](FakeRuntime(runner))
    assert result.cleanup_unknown is True
    assert runner.log[-5:] == ["term", ("grace", 2.0), "kill", "wait", "close"]


def test_pure_import_never_loads_shim_changes_signals_or_creates_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("unexpected runtime operation")

    monkeypatch.setitem(sys.modules, "ctypes", SimpleNamespace(CDLL=forbidden))
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(signal, "signal", forbidden)
    api()


@pytest.mark.parametrize("answer", [0, 1, -1, True, None])
def test_shim_fixed_abi_exact_zero_and_no_real_loader(
    monkeypatch: pytest.MonkeyPatch, answer: object
) -> None:
    module = api()
    calls: list[object] = []

    class Reset:
        argtypes: object = None
        restype: object = None

        def __call__(self) -> object:
            calls.append("reset")
            return answer

    reset = Reset()

    def load(path: str) -> object:
        calls.append(path)
        return SimpleNamespace(cua_probe_reset_sigchld=reset)

    monkeypatch.setitem(sys.modules, "ctypes", SimpleNamespace(CDLL=load, c_int=int))
    runtime_type = module["_SystemRuntime"]
    monkeypatch.setitem(runtime_type.admit.__globals__, "_admitted_main", lambda: True)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert runtime_type(Path("/private/own")).admit() is (
        type(answer) is int and answer == 0
    )
    assert calls == ["/private/own/sigchld_guard.dylib", "reset"]
    assert reset.argtypes == []
    assert reset.restype is int


def test_runtime_loader_is_unreachable_outside_dedicated_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(path: str) -> None:
        pytest.fail("loader must not run")

    monkeypatch.setitem(sys.modules, "ctypes", SimpleNamespace(CDLL=forbidden))
    assert api()["_SystemRuntime"](Path("/private/own")).admit() is False


def test_artifact_root_fixed_files_symlink_and_permissions(tmp_path: Path) -> None:
    module = api()
    tmp_path.chmod(0o700)
    for name in ("R", "A", "B", "A-copy", "sigchld_guard.dylib"):
        (tmp_path / name).write_bytes(b"synthetic")
    assert module["_artifact_root"](str(tmp_path)) == tmp_path
    tmp_path.chmod(0o755)
    assert module["_artifact_root"](str(tmp_path)) is None
    tmp_path.chmod(0o700)
    (tmp_path / "A-copy").unlink()
    (tmp_path / "A-copy").symlink_to(tmp_path / "A")
    assert module["_artifact_root"](str(tmp_path)) is None


# Nested fake OS classes keep this boundary isolated; no native operations run.
def test_system_ports_preserve_initial_exit_notification_and_bound_pipe_reads(  # noqa: C901
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    module = api()
    log: list[object] = []
    out_fd, err_fd, pid = 101, 102, 90001

    class Pipe:
        def __init__(self, fd: int) -> None:
            self.fd = fd

        def fileno(self) -> int:
            return self.fd

        def close(self) -> None:
            log.append(("close-pipe", self.fd))

    class Process:
        stdout, stderr = Pipe(out_fd), Pipe(err_fd)

        def __init__(self) -> None:
            self.pid = pid

        def wait(self) -> int:
            log.append("wait")
            return 0

        def poll(self) -> None:
            pytest.fail("early poll")

        def communicate(self) -> None:
            pytest.fail("early communicate")

    process = Process()
    options: dict[str, object] = {}

    def spawn(argv: list[str], **kwargs: object) -> Process:
        options.update(kwargs)
        log.append(argv)
        return process

    proc_filter, read_filter, add_flag, delete_flag, error_flag, exit_flag = range(1, 7)

    class Queue:
        reads = 0

        def control(
            self, changes: object, maximum: int, timeout: float
        ) -> list[object]:
            if changes is not None:
                assert maximum == 0  # Registration must not consume PROC NOTE_EXIT.
                log.append("register-or-delete")
                return []
            self.reads += 1
            if self.reads == 1:
                return [
                    SimpleNamespace(
                        ident=pid, filter=proc_filter, flags=0, fflags=exit_flag
                    ),
                    SimpleNamespace(ident=out_fd, filter=read_filter, flags=0),
                    SimpleNamespace(ident=err_fd, filter=read_filter, flags=0),
                ]
            return [SimpleNamespace(ident=out_fd, filter=read_filter, flags=0)]

        def close(self) -> None:
            log.append("close-queue")

    queue = Queue()
    fake_select = SimpleNamespace(
        kqueue=lambda: queue,
        kevent=lambda ident, **kwargs: (ident, kwargs),
        KQ_FILTER_PROC=proc_filter,
        KQ_FILTER_READ=read_filter,
        KQ_EV_ADD=add_flag,
        KQ_EV_DELETE=delete_flag,
        KQ_EV_ERROR=error_flag,
        KQ_NOTE_EXIT=exit_flag,
    )
    chunks = [wire(passed()), b""]

    def read(fd: int, limit: int) -> bytes:
        assert limit == (1025 if fd == out_fd else 1)
        return chunks.pop(0) if fd == out_fd else b""

    monkeypatch.setitem(sys.modules, "select", fake_select)
    monkeypatch.setattr(subprocess, "Popen", spawn)
    monkeypatch.setattr(os, "set_blocking", lambda _fd, _value: None)
    monkeypatch.setattr(os, "read", read)
    runner = module["_SystemRunner"](Path("/private/own"))

    class Runtime(FakeRuntime):
        def reserve(self) -> object:
            return runner

    holder = FakeRunner(module, [])
    result = module["supervise"](Runtime(holder))
    assert result.status == "passed"
    assert log.count("wait") == 1
    assert log[0] == ["/private/own/R", "runtime_observations", "/private/own"]
    assert log[-4:] == [
        "wait",
        ("close-pipe", out_fd),
        ("close-pipe", err_fd),
        "close-queue",
    ]
    assert options["env"] == {
        "PATH": "/usr/bin:/bin",
        "LANG": "C",
        "LC_ALL": "C",
        "TZ": "UTC",
    }
    assert options["close_fds"] is True
    assert options["start_new_session"] is True


@pytest.mark.parametrize(
    ("self_done", "other_done", "spawned"), [(False, False, 1), (True, False, 2)]
)
def test_owned_child_records_follow_sequential_case_prefix(
    *, self_done: bool, other_done: bool, spawned: int
) -> None:
    value = passed() | {
        "status": "failed",
        "reason": "api",
        "self_case_passed": self_done,
        "other_build_case_passed": other_done,
        "same_build_case_passed": False,
        "children_spawned": spawned,
        "children_reaped": spawned,
        "intentional_execs": spawned,
    }
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        api()["ProbeReceipt"].from_dict(value)


def test_runtime_main_refuses_non_dedicated_entry_before_root_or_loader(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = api()
    monkeypatch.setattr(
        sys,
        "argv",
        [str(_SCRIPT), "runtime_observations", "/private/not-an-artifact-root"],
    )
    with pytest.raises(SystemExit) as stopped:
        module["main"]()
    assert stopped.value.code == _UNAVAILABLE_EXIT
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "unavailable"
    assert result["reason"] == "ownership"
    assert result["cleanup_unknown"] is False


def test_linux_pure_import_never_imports_native_adapters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    for name in ("select", "ctypes", "subprocess"):
        monkeypatch.setitem(sys.modules, name, None)
    api()


@pytest.mark.parametrize("operation", ["start", "observe", "_arm"])
def test_linux_concrete_runner_refuses_before_native_import_or_ports(
    monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    module = api()
    monkeypatch.setattr(sys, "platform", "linux")
    for name in ("select", "ctypes", "subprocess"):
        monkeypatch.setitem(sys.modules, name, None)
    runner = module["_SystemRunner"](Path("/private/own"))
    action = getattr(runner, operation)
    arguments = (1.0,) if operation == "observe" else ()
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        action(*arguments)
    assert vars(runner)["_process"] is None
    assert vars(runner)["_queue"] is None


def test_linux_runtime_refuses_even_dedicated_entry_before_shim(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = api()
    runtime_type = module["_SystemRuntime"]
    monkeypatch.setitem(runtime_type.admit.__globals__, "_admitted_main", lambda: True)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "ctypes", None)
    assert runtime_type(Path("/private/own")).admit() is False


def test_darwin_observe_rejects_error_event_before_payload_without_native_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = api()
    calls: list[str] = []

    class ErrorEvent:
        flags = 1

        @property
        def filter(self) -> int:
            pytest.fail("error event payload must not be read")

    class Queue:
        def control(
            self, changes: object, max_events: int, timeout: float
        ) -> list[ErrorEvent]:
            expected_events = 3
            assert changes is None
            assert max_events == expected_events
            assert timeout == 1.0
            calls.append("control")
            return [ErrorEvent()]

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(
        sys.modules, "select", SimpleNamespace(kqueue=Queue, KQ_EV_ERROR=1)
    )
    runner = module["_SystemRunner"](Path("/private/own"))
    vars(runner).update(
        _process=SimpleNamespace(pid=99, stdout=object(), stderr=object()),
        _queue=Queue(),
        _registered=True,
    )
    with pytest.raises(ValueError, match=r"^Invalid probe evidence$"):
        runner.observe(1.0)
    assert calls == ["control"]
