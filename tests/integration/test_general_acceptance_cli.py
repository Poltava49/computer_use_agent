# Copyright 2026 Computer Use Agent contributors
"""Offline CLI protocol and synthetic partial output failures."""

import importlib
import io
import json
import subprocess
import sys
from types import ModuleType
from unittest.mock import patch

import pytest


def api() -> ModuleType:
    return importlib.import_module("computer_use_agent.general_acceptance")


def payload() -> dict[str, object]:
    return {
        "schema_version": 1,
        "candidate": {"source_sha": None, "binary_sha256": None, "prompt_sha256": None},
        "fixtures": {
            name: {
                "source_sha256": None,
                "binary_sha256": None,
                "instance_sha256": None,
            }
            for name in ["browser_a", "native_a", "browser_b", "native_b", "scroll"]
        },
    }


@pytest.mark.parametrize(
    "data",
    [
        b"{",
        b'{"schema_version":1,"schema_version":1}',
        b"NaN",
        b"Infinity",
        b"\xff",
        b"x" * (1048576 + 1),
    ],
)
def test_real_stdio_invalid_input_closed(data: bytes) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "computer_use_agent.general_acceptance", "plan"],
        input=data,
        capture_output=True,
        timeout=10,
        check=False,
    )
    invalid_input_exit = 2
    assert result.returncode == invalid_input_exit
    assert json.loads(result.stdout) == {"error": "acceptance_invalid_input"}
    assert result.stderr == b""


def test_real_stdio_round_trip() -> None:
    def run(operation: str, data: object) -> dict[str, object]:
        # Operation is one of the three literal test calls below.
        result = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "computer_use_agent.general_acceptance", operation],
            input=json.dumps(data).encode(),
            capture_output=True,
            timeout=10,
            check=False,
        )
        assert result.returncode == 0
        assert result.stderr == b""
        decoded: dict[str, object] = json.loads(result.stdout)
        return decoded

    data = run("plan", payload())
    assert run("validate", data) == {
        "schema_valid": True,
        "attempt_count": 16,
        "evidence_level": "declarations_only",
    }
    summary = run("summarize", data)
    assert summary["readiness"] == "not_proven"
    assert summary["timing_claim"] == "not_proven"
    assert summary["evidence_level"] == "declarations_only"


@pytest.mark.parametrize("phase", ["write", "flush"])
@pytest.mark.parametrize("exception", [BrokenPipeError, OSError, KeyboardInterrupt])
def test_partial_output_never_retried(
    phase: str, exception: type[BaseException]
) -> None:
    module = api()

    class Input:
        buffer = io.BytesIO(json.dumps(payload()).encode())

    class Output:
        writes = 0
        flushes = 0
        prefix = ""

        def write(self, text: str) -> int:
            self.writes += 1
            self.prefix += text[:5]
            if phase == "write":
                raise exception
            return len(text)

        def flush(self) -> None:
            self.flushes += 1
            if phase == "flush":
                raise exception

    output = Output()
    with (
        patch.object(module.sys, "stdin", Input()),
        patch.object(module.sys, "stdout", output),
    ):
        code = module.main(["plan"])
    expected = 130 if exception is KeyboardInterrupt else 2
    assert code == expected
    assert output.writes == 1
    assert output.flushes <= 1


def test_interrupt_before_output_closed_cancelled() -> None:
    module = api()

    class Input:
        @property
        def buffer(self) -> object:
            raise KeyboardInterrupt

    output = io.StringIO()
    with (
        patch.object(module.sys, "stdin", Input()),
        patch.object(module.sys, "stdout", output),
    ):
        interrupted_exit = 130
        assert module.main(["plan"]) == interrupted_exit
    assert json.loads(output.getvalue()) == {"error": "acceptance_cancelled"}
