# Copyright 2026 Computer Use Agent contributors
import asyncio
import json
import runpy
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

_ACCEPTED_STEPS = 5
_SCRIPT = Path(__file__).parents[1] / "manual/codex_picker_smoke.py"


def test_catalog_prompt_requires_exact_complete_frame() -> None:
    parse = runpy.run_path(str(_SCRIPT))["catalog_prompt"]
    valid = (
        b'[{"index":0,"role":"checkbox","enabled":true},'
        b'{"index":1,"role":"checkbox","enabled":true}]\nReply PICK N\n> '
    )
    assert parse(valid) == b"PICK 0\n"
    for value in (valid[:-2], valid.replace(b"true", b"1"), valid + b"EXTRA"):
        with pytest.raises(ValueError, match="confirmation_failed"):
            parse(value)


def test_preview_prompt_rejects_noncanonical_and_private_data() -> None:
    parse = runpy.run_path(str(_SCRIPT))["preview_prompt"]
    nonce = "00000000-0000-4000-8000-000000000001"
    raw = (
        '{"role":"checkbox","checked":false,"writable":true,"challenge":"'
        + nonce
        + '"}\nReply CONFIRM '
        + nonce
        + "\n> "
    ).encode()
    assert parse(raw) == ("CONFIRM " + nonce + "\n").encode()
    for value in (
        raw[:-2],
        raw.replace(b"false", b"0"),
        raw.replace(b"checkbox", b"SECRET"),
    ):
        with pytest.raises(ValueError, match="confirmation_failed"):
            parse(value)


def test_driver_waits_for_entire_prompt_and_has_no_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = runpy.run_path(str(_SCRIPT))
    chunks = iter(
        [
            b'[{"index":0,"role":"checkbox","enabled":true},',
            b'{"index":1,"role":"checkbox","enabled":true}]\nReply PICK N\n>',
            b" ",
            (
                b'{"role":"checkbox","checked":false,"writable":true,"challenge":'
                b'"00000000-0000-4000-8000-000000000001"}\nReply CONFIRM '
                b"00000000-0000-4000-8000-000000000001\n> "
            ),
        ]
    )
    reads = 0
    writes: list[tuple[int, bytes]] = []

    def read(_fd: int, _size: int) -> bytes:
        nonlocal reads
        reads += 1
        return next(chunks)

    def write(_fd: int, value: bytes) -> int:
        writes.append((reads, value))
        return len(value)

    monkeypatch.setattr(module["select"], "select", lambda *_args: ([42], [], []))
    monkeypatch.setattr(module["os"], "read", read)
    monkeypatch.setattr(module["os"], "write", write)
    module["driver"](42, threading.Event())
    assert writes == [
        (3, b"PICK 0\n"),
        (4, b"CONFIRM 00000000-0000-4000-8000-000000000001\n"),
    ]


def test_driver_stop_does_not_read_or_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    module = runpy.run_path(str(_SCRIPT))
    stop = threading.Event()
    stop.set()
    monkeypatch.setattr(module["os"], "read", lambda *_args: pytest.fail("read"))
    monkeypatch.setattr(module["os"], "write", lambda *_args: pytest.fail("write"))
    module["driver"](42, stop)


def test_drain_retains_worker_through_repeated_cancellation() -> None:
    drain = runpy.run_path(str(_SCRIPT))["drain"]

    async def scenario() -> None:
        release = asyncio.Event()
        worker = asyncio.create_task(release.wait())
        owner = asyncio.create_task(drain(worker))
        await asyncio.sleep(0)
        owner.cancel()
        await asyncio.sleep(0)
        owner.cancel()
        await asyncio.sleep(0)
        assert not worker.cancelled()
        assert not owner.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await owner
        assert worker.done()
        assert not worker.cancelled()

    asyncio.run(scenario())


def test_cleanup_attempts_both_fds_and_app_after_worker_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = runpy.run_path(str(_SCRIPT))
    failing_fd = 41
    closed: list[int] = []
    cleaned: list[object] = []

    async def cleanup(child: object) -> None:
        cleaned.append(child)

    def close(fd: int) -> None:
        closed.append(fd)
        if fd == failing_fd:
            message = "SECRET"
            raise OSError(message)

    async def failed() -> None:
        message = "SECRET"
        raise ValueError(message)

    async def scenario() -> None:
        runtime = module["Runtime"](
            tmp_path,
            SimpleNamespace(old=SimpleNamespace(cleanup=cleanup)),
        )
        runtime.master, runtime.slave = 41, 42
        runtime.child = object()
        runtime.status = "passed"
        runtime.operator = asyncio.create_task(failed())
        assert await runtime.finish() == ("failed", False)
        assert cleaned == [runtime.child]

    monkeypatch.setattr(module["os"], "close", close)
    asyncio.run(scenario())
    assert closed == [41, 42]


def test_safe_counter_diagnostic_classifies_bad_json_and_is_preserved(
    tmp_path: Path,
) -> None:
    module = runpy.run_path(str(_SCRIPT))
    runtime = module["Runtime"](tmp_path, SimpleNamespace())
    diagnostic = {
        "stage": "counter",
        "error_code": "invalid_counter",
        "accepted_steps": 5,
        "pending_calls": 0,
        "event_counts": {"turn.completed": 1},
    }
    (tmp_path / "diagnostics.json").write_text(json.dumps(diagnostic))
    runtime.status = runtime.validation_status()
    runtime.primary_status = runtime.status
    runtime.persist("complete")
    saved = json.loads((tmp_path / "state.json").read_text())
    assert saved["status"] == "invalid_counter"
    assert saved["accepted_steps"] == diagnostic["accepted_steps"]
    assert saved["pending_calls"] == 0
    assert saved["retry_allowed"] is False
    assert saved["event_counts"] == diagnostic["event_counts"]


def test_served_without_closed_is_failed_cleanup(tmp_path: Path) -> None:
    module = runpy.run_path(str(_SCRIPT))
    runtime = module["Runtime"](tmp_path, SimpleNamespace())
    (tmp_path / "picker.served").touch()
    assert asyncio.run(runtime.finish()) == ("failed", False)


@pytest.mark.parametrize("failure", ["missing", "version", "login", "initial"])
def test_preflight_and_initial_counter_block_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
) -> None:
    module = runpy.run_path(str(_SCRIPT))
    support = module["load_support"]()
    commands: list[list[str]] = []
    spawned: list[object] = []
    cleaned: list[object] = []
    child = SimpleNamespace(pid=42, returncode=None)

    async def command(
        argv: list[str],
        _cwd: Path,
        _env: dict[str, str],
        _seconds: int,
    ) -> tuple[int, bytes, bytes]:
        commands.append(argv)
        if argv[-1] == "--version":
            value = b"SECRET" if failure == "version" else b"codex-cli 0.171.0"
        else:
            assert argv[-2:] == ["login", "status"]
            value = b"SECRET" if failure == "login" else b"Logged in using ChatGPT"
        return 0, value, b""

    async def spawn(
        _argv: list[str],
        _cwd: Path,
        _env: dict[str, str],
    ) -> object:
        spawned.append(child)
        (tmp_path / "fixture.json").write_text('{"SECRET":true}')
        return child

    async def cleanup(process: object) -> None:
        cleaned.append(process)

    support.old = SimpleNamespace(
        environment=support.old.environment,
        event_counts=support.old.event_counts,
        save_diagnostic=support.old.save_diagnostic,
        command=command,
        spawn=spawn,
        cleanup=cleanup,
    )
    monkeypatch.setitem(module["run"].__globals__, "load_support", lambda: support)
    monkeypatch.setattr(
        module["shutil"],
        "which",
        lambda _name: None if failure == "missing" else "/fake/codex",
    )
    expected = {
        "missing": "unsupported_cli",
        "version": "unsupported_cli",
        "login": "auth_required",
        "initial": "invalid_counter",
    }[failure]
    assert (
        asyncio.run(
            module["run"](
                tmp_path / "app",
                model="configured",
                effort="medium",
                root=tmp_path,
            )
        )
        == expected
    )
    assert all("exec" not in command for command in commands)
    assert spawned == cleaned == ([child] if failure == "initial" else [])
    saved = (tmp_path / "state.json").read_text()
    assert "SECRET" not in saved
    assert json.loads(saved)["retry_allowed"] is False


def test_driver_rejects_oversized_frame_without_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = runpy.run_path(str(_SCRIPT))
    monkeypatch.setattr(module["select"], "select", lambda *_args: ([42], [], []))
    monkeypatch.setattr(module["os"], "read", lambda *_args: b"SECRET" * 800)
    monkeypatch.setattr(module["os"], "write", lambda *_args: pytest.fail("reply"))
    with pytest.raises(ValueError, match="confirmation_failed"):
        module["driver"](42, threading.Event())


def test_finish_retains_driver_before_failing_app_cleanup(tmp_path: Path) -> None:
    module = runpy.run_path(str(_SCRIPT))
    cleaned: list[object] = []

    async def cleanup(child: object) -> None:
        cleaned.append(child)
        message = "SECRET"
        raise OSError(message)

    async def scenario() -> None:
        release = asyncio.Event()
        worker = asyncio.create_task(release.wait())
        runtime = module["Runtime"](
            tmp_path,
            SimpleNamespace(old=SimpleNamespace(cleanup=cleanup)),
        )
        runtime.operator = worker
        runtime.child = object()
        owner = asyncio.create_task(runtime.finish())
        await asyncio.sleep(0)
        owner.cancel()
        await asyncio.sleep(0)
        owner.cancel()
        await asyncio.sleep(0)
        assert not worker.cancelled()
        assert not cleaned
        release.set()
        assert await owner == ("failed", True)
        assert cleaned == [runtime.child]
        assert worker.done()

    asyncio.run(scenario())


def test_malformed_final_counter_keeps_counter_classification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = runpy.run_path(str(_SCRIPT))
    support = module["load_support"]()
    runtime = module["Runtime"](tmp_path, support)

    async def execute(_self: object, _app: Path, _model: str, _effort: str) -> None:
        runtime.stage = "validation"
        state = tmp_path / "fixture.json"
        state.write_text("SECRET invalid JSON")
        try:
            support.check_counter(state, applied=True)
        finally:
            support.old.save_diagnostic(
                tmp_path,
                "counter",
                error_code="invalid_counter",
                progress={"accepted_steps": 5, "pending_calls": 0},
            )

    monkeypatch.setitem(module["run"].__globals__, "Runtime", lambda *_args: runtime)
    monkeypatch.setattr(type(runtime), "execute", execute)
    assert (
        asyncio.run(
            module["run"](
                tmp_path / "app",
                model="configured",
                effort="medium",
                root=tmp_path,
            )
        )
        == "invalid_counter"
    )
    saved = (tmp_path / "state.json").read_text()
    assert "SECRET" not in saved
    assert json.loads(saved)["accepted_steps"] == _ACCEPTED_STEPS


def test_capture_keeps_partial_output_when_cancelled(tmp_path: Path) -> None:
    module = runpy.run_path(str(_SCRIPT))

    async def scenario() -> None:
        runtime = module["Runtime"](
            tmp_path,
            SimpleNamespace(old=SimpleNamespace(MAX_OUTPUT=4096)),
        )
        stream = asyncio.StreamReader()
        stream.feed_data(b'{"type":"turn.started"}\n')
        capture = asyncio.create_task(runtime.collect(stream, stderr=False))
        await asyncio.sleep(0)
        capture.cancel()
        with pytest.raises(asyncio.CancelledError):
            await capture
        assert runtime.out == b'{"type":"turn.started"}\n'

    asyncio.run(scenario())
