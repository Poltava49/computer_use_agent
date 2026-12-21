# Copyright 2026 Computer Use Agent contributors
import asyncio
import importlib.util
import tomllib
from pathlib import Path
from types import ModuleType

import pytest


def load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "codex_smoke", Path(__file__).parents[1] / "manual/codex_smoke.py"
    )
    assert spec
    assert spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_subscription_environment() -> None:
    module = load_runner()
    result = module.environment(
        {
            "PATH": "/bin",
            "OPENAI_API_KEY": "secret",
            "CODEX_API_KEY": "secret",
            "CODEX_HOME": "/auth",
        }
    )
    assert result == {"PATH": "/bin", "CODEX_HOME": "/auth"}


def test_requires_consent() -> None:
    module = load_runner()
    with pytest.raises(SystemExit):
        module.main([])


def test_bounded_capture() -> None:

    module = load_runner()

    async def run() -> None:
        reader = asyncio.StreamReader()
        reader.feed_data(b"x" * (module.MAX_OUTPUT + 1))
        reader.feed_eof()
        with pytest.raises(ValueError, match="output_limit"):
            await module.capture(reader)

    asyncio.run(run())


def test_isolated_arguments(tmp_path: Path) -> None:
    module = load_runner()
    argv = module.arguments(
        "/codex",
        tmp_path,
        tmp_path / "work",
        Path("/fixture"),
        model="role-model",
        effort="medium",
    )
    assert "--ignore-user-config" in argv
    assert "--ephemeral" in argv
    assert "--strict-config" in argv
    assert "read-only" in argv
    assert 'forced_login_method="chatgpt"' in argv
    assert "features.shell_tool=false" in argv
    assert "agents.enabled=false" in argv
    assert 'features.code_mode.direct_only_tool_namespaces=["mcp__cua"]' in argv
    assert "features.code_mode.enabled=false" in argv
    assert "features.code_mode=false" not in argv
    assert not any(value.startswith("code_mode.") for value in argv)
    overrides = [argv[index + 1] for index, value in enumerate(argv) if value == "-c"]
    parsed = tomllib.loads("\n".join(overrides))
    cua = parsed["mcp_servers"]["cua"]
    assert cua["enabled_tools"] == ["observe", "set_checked"]
    assert cua["default_tools_approval_mode"] == "prompt"
    assert cua["startup_readiness"] == "connection"
    assert cua["tools"] == {
        "observe": {"approval_mode": "approve"},
        "set_checked": {"approval_mode": "approve"},
    }
    assert "features.multi_agent=false" not in argv
    assert "features.multi_agent_v2=false" in argv
    assert parsed["features"]["code_mode_host"] is True
    assert parsed["features"]["code_mode_host_grpc"] is False
    assert parsed["features"]["shell_tool"] is False
    assert parsed["features"]["unified_exec"] is False
    assert parsed["approval_policy"] == "never"
    assert parsed["web_search"] == "disabled"
    assert parsed["features"]["code_mode"] == {
        "enabled": False,
        "direct_only_tool_namespaces": ["mcp__cua"],
    }
    assert "--trust" not in argv
    assert "--ignore-rules" not in argv


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (b"usage limit SECRET", "quota_exhausted"),
        (b"401 unauthorized SECRET", "auth_required"),
        (b"login expired SECRET", "auth_required"),
        (b"token_expired SECRET", "auth_required"),
        (b"other SECRET", "execution_failed"),
    ],
)
def test_execution_failure_stops_without_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, message: bytes, expected: str
) -> None:
    module = load_runner()
    calls: list[list[str]] = []

    async def command(argv: list[str], *_args: object) -> tuple[int, bytes, bytes]:
        calls.append(argv)
        if "--version" in argv:
            return 0, b"codex-cli 0.171.0", b""
        if "login" in argv:
            return 0, b"Logged in using ChatGPT", b""
        return 1, b"", message

    monkeypatch.setattr(module, "command", command)
    monkeypatch.setattr(module.shutil, "which", lambda _: "/codex")
    assert (
        asyncio.run(
            module.run(Path("/fixture"), model="model", effort="medium", root=tmp_path)
        )
        == expected
    )
    assert sum("exec" in call for call in calls) == 1
    assert not list(tmp_path.rglob("*.log"))


@pytest.mark.parametrize("cancelled", [False, True])
def test_timeout_stops_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, cancelled: bool
) -> None:
    module = load_runner()
    stopped = []

    class Process:
        returncode = None

        def __init__(self) -> None:
            self.stdout = asyncio.StreamReader()
            self.stderr = asyncio.StreamReader()

        async def wait(self) -> int:
            return 0

    async def spawn(*_args: object, **_kwargs: object) -> Process:
        return Process()

    async def stop(_process: object) -> None:
        stopped.append(True)

    monkeypatch.setattr(module.asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(module, "stop", stop)

    async def run() -> None:
        task = asyncio.create_task(
            module.command(["/codex"], tmp_path, {}, 10 if cancelled else 0)
        )
        await asyncio.sleep(0)
        if cancelled:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancelled else TimeoutError):
            await task

    asyncio.run(run())
    assert stopped == [True]


def test_final_message_after_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json  # noqa: PLC0415 -- local fixture serialization.

    module = load_runner()

    class Proof:
        def feed(self, _event: object) -> None:
            pass

        def finish(self) -> None:
            pass

    monkeypatch.setattr(module, "evidence", Proof)
    state = tmp_path / "fixture.json"
    state.write_text('{"checked":true,"writes":1}')
    messages = [
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": "Working now"},
        },
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": '{"status":"completed"}'},
        },
        {"type": "turn.completed"},
    ]
    module.validate(b"\n".join(json.dumps(item).encode() for item in messages), state)


def test_overall_deadline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = load_runner()

    async def blocked(*_args: object, **_kwargs: object) -> str:
        await asyncio.Event().wait()
        return "passed"

    monkeypatch.setattr(module, "run", blocked)
    monkeypatch.setattr(module, "DEADLINE", 0)
    with pytest.raises(TimeoutError):
        asyncio.run(
            module.bounded_run(
                Path("/fixture"), model="model", effort="medium", root=tmp_path
            )
        )


def test_failed_evidence_retains_only_safe_diagnostics(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json  # noqa: PLC0415 -- diagnostic fixture serialization.

    module = load_runner()

    class Proof:
        def feed(self, _event: object) -> None:
            message = "SECRET private path and narration"
            raise ValueError(message)

        def finish(self) -> None:
            pass

        def summary(self) -> dict[str, object]:
            return {"accepted_steps": 0, "pending_calls": 0, "terminal": False}

    monkeypatch.setattr(module, "evidence", Proof)
    event = {
        "type": "item.completed",
        "item": {
            "type": "mcp_tool_call",
            "tool": "observe",
            "status": "completed",
            "arguments": {"secret": "SECRET"},
            "result": {
                "structured_content": {"reason": "unsupported", "title": "SECRET"}
            },
        },
    }
    with pytest.raises(ValueError, match="SECRET"):
        module.validate(json.dumps(event).encode(), tmp_path / "fixture.json")
    diagnostic = json.loads((tmp_path / "diagnostics.json").read_text())
    assert diagnostic["stage"] == "evidence"
    assert diagnostic["error_code"] == "invalid_evidence"
    assert diagnostic["accepted_steps"] == 0
    assert "unsupported" in json.dumps(diagnostic)
    assert "SECRET" not in json.dumps(diagnostic)


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Transport closed SECRET/path", "transport_closed"),
        ("Connection closed SECRET/path", "connection_closed"),
        ("Request timed out SECRET/path", "timeout"),
        ("Unknown tool SECRET/path", "unknown_tool"),
        ("Invalid arguments SECRET/path", "invalid_arguments"),
        ("Approval denied SECRET/path", "approval_denied"),
        ("Permission denied SECRET/path", "permission_denied"),
        ("Unsupported SECRET/path", "unsupported"),
        ("Access denied SECRET/path", "denied"),
        ("SECRET/path arbitrary private text", "unexpected"),
    ],
)
def test_transport_error_diagnostics_are_finite(message: str, expected: str) -> None:
    import json  # noqa: PLC0415 -- safe diagnostic fixture serialization.

    module = load_runner()
    events = [
        {
            "type": "item.completed",
            "item": {"type": "error", "message": "SECRET startup"},
        },
        {
            "type": "item.completed",
            "item": {
                "type": "mcp_tool_call",
                "tool": "observe",
                "status": "failed",
                "error": {"message": message},
            },
        },
    ]
    summary = module.event_counts(
        b"\n".join(json.dumps(event).encode() for event in events)
    )
    encoded = json.dumps(summary)
    assert summary["item.completed:error:unexpected"] == 1
    assert (
        summary[
            "item.completed:mcp_tool_call:" + expected + ":observe:failed:unexpected"
        ]
        == 1
    )
    assert "SECRET" not in encoded


@pytest.mark.parametrize("failure", ["directory", "state"])
def test_storage_failure_does_not_expose_private_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    module = load_runner()
    executable = tmp_path / "fixture"
    executable.touch()
    monkeypatch.setattr(module.sys, "platform", "darwin")

    def fail(*_args: object, **_kwargs: object) -> str:
        message = "SECRET private path"
        raise OSError(message)

    async def passed(*_args: object, **_kwargs: object) -> str:
        return "passed"

    monkeypatch.setattr(module, "bounded_run", passed)
    if failure == "directory":
        monkeypatch.setattr(module.tempfile, "mkdtemp", fail)
    else:
        monkeypatch.setattr(module.tempfile, "mkdtemp", lambda **_kwargs: str(tmp_path))
        monkeypatch.setattr(Path, "write_text", fail)
    with pytest.raises(SystemExit) as stopped:
        module.main(
            [
                "--test-app",
                str(executable),
                "--model",
                "model",
                "--reasoning",
                "medium",
                "--allow-test-window",
            ]
        )
    assert stopped.value.code == 1
    captured = capsys.readouterr()
    assert "codex_smoke_state_error" in captured.err
    assert "SECRET" not in captured.err + captured.out
    assert "Traceback" not in captured.err


def test_cancelled_spawn_retains_and_stops_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_runner()
    stopped = []

    async def run() -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        class Process:
            returncode = None

        process = Process()

        async def create(*_args: object, **_kwargs: object) -> Process:
            entered.set()
            await release.wait()
            return process

        async def stop(value: object) -> None:
            stopped.append(value)

        monkeypatch.setattr(module.asyncio, "create_subprocess_exec", create)
        monkeypatch.setattr(module, "stop", stop)
        task = asyncio.create_task(module.command(["/codex"], tmp_path, {}, 30))
        await entered.wait()
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert stopped == [process]

    asyncio.run(run())


def test_code_mode_warning_retains_no_private_reason() -> None:
    import json  # noqa: PLC0415 -- diagnostic fixture serialization.

    module = load_runner()
    event = {
        "type": "item.completed",
        "item": {
            "type": "error",
            "message": "Code Mode is unavailable because SECRET/private/path",
        },
    }
    summary = module.event_counts(json.dumps(event).encode())
    assert summary == {"item.completed:error:code_mode_unavailable": 1}
    assert "SECRET" not in json.dumps(summary)
    assert module.error_label("Unrelated SECRET Code Mode") == "unexpected"
