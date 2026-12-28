# Copyright 2026 Computer Use Agent contributors
"""Independent fake-only checks; never starts the real Codex."""

import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Never, Protocol, cast

import pytest

from computer_use_agent import codex_transport as ct

CANARY = "PRIVATE-CANARY-161"
FINAL = {
    "schema_version": 1,
    "task_id": "00000000-0000-0000-0000-000000000001",
    "snapshot_id": "00000000-0000-0000-0000-000000000002",
    "context_ref": "00000000-0000-0000-0000-000000000003",
    "generation": 1,
    "decision": {"kind": "clarify", "question": "Какой элемент?"},
}


class _SignalTrace(Protocol):
    @property
    def records(self) -> list[dict[str, str | int | None]]: ...

    def __call__(self, pid: int, sig: int) -> None: ...


def _cleanup_trace() -> _SignalTrace:
    helper = Path(__file__).parents[1] / "manual" / "cleanup_signal_trace.py"
    factory = runpy.run_path(str(helper))["CleanupSignalTrace"]
    return cast("_SignalTrace", factory())


def lines(*events: object) -> bytes:
    return b"".join((json.dumps(x, ensure_ascii=False) + "\n").encode() for x in events)


def finals() -> list[dict[str, object]]:
    return [
        {
            "type": "item.completed",
            "item": {
                "id": "msg1",
                "type": "agent_message",
                "text": json.dumps(FINAL, ensure_ascii=False),
            },
        },
        {"type": "turn.completed", "usage": {"input_tokens": 2, "output_tokens": 2}},
    ]


class TransportChecks(unittest.TestCase):
    def frame(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "prompt": "Синтетическое поручение",
            "schema": {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
            "timeout_ms": 10000,
        }

    def test_request_invalid(self) -> None:
        variants = []
        for value in (True, 0, 10001, 1.5):
            f = self.frame()
            f["timeout_ms"] = value
            variants.append(f)
        for prompt_value in ("", "X\x00Y", "X" * 131073):
            f = self.frame()
            f["prompt"] = prompt_value
            variants.append(f)
        f = self.frame()
        f["extra"] = CANARY
        variants.append(f)
        for f in variants:
            with (
                self.subTest(keys=list(f)),
                pytest.raises(ValueError, match="Invalid request"),
            ):
                ct.CodexRequest.from_dict(f)

    def test_request_valid_bounds(self) -> None:
        for timeout in (1, 10000):
            f = self.frame()
            f["timeout_ms"] = timeout
            ct.CodexRequest.from_dict(f)
        f = self.frame()
        f["prompt"] = "X" * 131072
        ct.CodexRequest.from_dict(f)

    def test_argv_isolation(self) -> None:
        argv = ct.build_argv(
            Path("/synthetic/codex"),
            Path("/private/tmp/empty space"),
            Path("/private/tmp/schema.json"),
        )
        for opt in ("--ignore-user-config", "--strict-config", "--ephemeral"):
            assert opt in argv
        assert argv[argv.index("--model") + 1] == "gpt-6.1-terra"
        assert argv[argv.index("--sandbox") + 1] == "read-only"
        settings = {}
        for i, x in enumerate(argv):
            if x == "-c":
                k, v = argv[i + 1].split("=", 1)
                settings[k] = json.loads(v)
        assert settings["forced_login_method"] == "chatgpt"
        assert settings["model_reasoning_effort"] == "medium"
        for k in (
            "shell_tool",
            "unified_exec",
            "hooks",
            "apps",
            "plugins",
            "browser_use",
            "computer_use",
            "code_mode_host",
            "shell_snapshot",
            "sleep_tool",
            "tool_suggest",
            "goals",
        ):
            assert not settings["features." + k]
        assert settings["features.skip_host_skill_discovery"]

    def test_environment_private(self) -> None:
        r = ct.environment(
            {
                "HOME": "/synthetic",
                "PATH": "/usr/bin:/bin",
                "OPENAI_API_KEY": CANARY,
                "OPENAI_BASE_URL": CANARY,
                "SECRET": CANARY,
            }
        )
        assert CANARY not in json.dumps(r)
        assert r["HOME"] == "/synthetic"

    def test_cancel_before_spawn(self) -> None:
        calls = []

        def factory(*args: object, **kwargs: object) -> Never:
            calls.append(1)
            msg = "no spawn"
            raise AssertionError(msg)

        req = ct.CodexRequest.from_dict(self.frame())
        r = ct.run_codex(
            req, codex=Path("/bin/sh"), cancel=lambda: True, process_factory=factory
        )
        assert r["status"] == "cancelled"
        assert r["reason"] == "cancelled"
        assert calls == []

    def test_fake_cli_success_error(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cua161-independent-cli-") as name:
            root = Path(name)
            for kind in ("success", "error"):
                script = root / ("fake-" + kind)
                events = (
                    finals()
                    if kind == "success"
                    else [
                        {
                            "type": "item.completed",
                            "item": {"type": "error", "message": CANARY},
                        }
                    ]
                )
                content = lines(*events)
                script.write_text(
                    "#!" + sys.executable + "\nimport sys\nprompt=sys.stdin.read()\n"
                    "assert prompt\nsys.stdout.buffer.write("
                    + repr(content)
                    + ")\nsys.stdout.flush()\n"
                )
                script.chmod(448)
                r = ct.run_codex(ct.CodexRequest.from_dict(self.frame()), codex=script)
                assert r["status"] == ("completed" if kind == "success" else "failed")
                assert CANARY not in json.dumps(r, ensure_ascii=False)


def test_descendant_pipe_deadline(tmp_path: Path) -> None:
    """An exited leader must not leave a descendant holding the output pipe."""
    script = tmp_path / "fake-descendant"
    script.write_text(
        "#!" + sys.executable + "\n"
        "import os, signal, sys\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        "sys.stdin.read()\n"
        "child = os.fork()\n"
        "if child == 0:\n"
        "    while True: signal.pause()\n"
        "os._exit(0)\n"
    )
    script.chmod(0o700)
    request = ct.CodexRequest.from_dict(
        {
            "schema_version": 1,
            "prompt": "synthetic",
            "schema": {"type": "object"},
            "timeout_ms": 1000,
        }
    )
    trace = _cleanup_trace()
    result = ct.run_codex(request, codex=script, signal_group=trace)
    assert result["status"] == "failed"
    assert result["reason"] == "deadline"
    diagnostics = result["diagnostics"]
    assert isinstance(diagnostics, dict)
    assert diagnostics["cleanup_failed"] is False, trace.records


def test_stdout_and_stderr_total_limit(tmp_path: Path) -> None:
    """Stderr consumes the same bounded budget as stdout."""
    script = tmp_path / "fake-output"
    script.write_text(
        "#!" + sys.executable + "\nimport sys\n"
        "sys.stdin.read()\nsys.stderr.buffer.write(b'X' * 1048577)\n"
        "sys.stderr.flush()\n"
    )
    script.chmod(0o700)
    request = ct.CodexRequest.from_dict(
        {
            "schema_version": 1,
            "prompt": "synthetic",
            "schema": {"type": "object"},
            "timeout_ms": 10000,
        }
    )
    result = ct.run_codex(request, codex=script)
    assert result["status"] == "failed"
    assert result["reason"] == "output_limit"


def test_spawn_failure_does_not_retry() -> None:
    calls: list[int] = []

    def fail_spawn(*args: object, **kwargs: object) -> Never:
        calls.append(1)
        raise OSError(CANARY)

    request = ct.CodexRequest.from_dict(
        {
            "schema_version": 1,
            "prompt": "synthetic",
            "schema": {"type": "object"},
            "timeout_ms": 10000,
        }
    )
    result = ct.run_codex(request, codex=Path("/bin/sh"), process_factory=fail_spawn)
    assert result["status"] == "failed"
    assert result["reason"] == "spawn_failed"
    assert calls == [1]
    assert CANARY not in json.dumps(result)
