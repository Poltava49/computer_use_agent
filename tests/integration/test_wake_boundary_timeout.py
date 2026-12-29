# Copyright 2026 Computer Use Agent contributors
"""Real runner boundary with a synthetic subprocess, no waiting or OS effects."""

import contextlib
import importlib.util
import io
import subprocess
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import pytest


def load_runner() -> ModuleType:
    path = (
        Path(__file__).resolve().parents[2]
        / "tests/native/voice_trial/wake_boundary_runner.py"
    )
    spec = importlib.util.spec_from_file_location("wake_boundary_runner", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("running", [True, False])
@pytest.mark.parametrize(
    "diagnostic",
    [
        b"whisper_check case=cancel stage=stop_requested elapsed_ms=42\n",
        b"",
        b"raw-secret-canary\n",
    ],
)
def test_timeout_preserves_closed_second_capture(
    *, running: bool, diagnostic: bytes
) -> None:
    module = load_runner()
    calls: list[int] = []
    timeout_code = 124
    owned_pid = 209

    class Child:
        pid = owned_pid
        returncode = -9

        def poll(self) -> int | None:
            return None if running else 0

        def communicate(self, *, timeout: int) -> tuple[bytes, bytes]:
            calls.append(timeout)
            if len(calls) == 1:
                msg = "owned"
                raise subprocess.TimeoutExpired(
                    msg, timeout, output=b"raw-first-secret"
                )
            return diagnostic + b"raw-second-secret\n", b"raw-stderr-secret\n"

    output = io.StringIO()
    with (
        patch.object(module.subprocess, "Popen", return_value=Child()) as spawn,
        patch.object(module.os, "killpg") as kill,
        contextlib.redirect_stdout(output),
    ):
        code = module.run_step(["owned-binary"], 10, "runtime")
    assert code == timeout_code
    assert calls == [10, 5]
    assert spawn.call_count == 1
    assert spawn.call_args.kwargs["start_new_session"] is True
    assert kill.call_count == int(running)
    if running:
        assert kill.call_args.args[0] == owned_pid
    lines = output.getvalue().splitlines()
    expected = (
        [diagnostic.decode().strip()] if diagnostic.startswith(b"whisper_check") else []
    )
    assert lines == [*expected, "phase=runtime status=TIMEOUT"]


@pytest.mark.parametrize("code", [0, 1, 23])
@pytest.mark.parametrize(("budget", "phase"), [(120, "compile"), (10, "runtime")])
def test_normal_exit_preserves_code_and_budget(
    code: int, budget: int, phase: str
) -> None:
    module = load_runner()
    calls: list[int] = []

    class Child:
        returncode = code

        def communicate(self, *, timeout: int) -> tuple[bytes, bytes]:
            calls.append(timeout)
            return b"", b""

    with (
        patch.object(module.subprocess, "Popen", return_value=Child()),
        patch.object(module.os, "killpg") as kill,
        contextlib.redirect_stdout(io.StringIO()) as output,
    ):
        assert module.run_step(["owned-binary"], budget, phase) == code
    assert calls == [budget]
    kill.assert_not_called()
    assert "status=PASS" not in output.getvalue()
