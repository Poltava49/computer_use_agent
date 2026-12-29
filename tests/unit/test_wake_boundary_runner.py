# Copyright 2026 Computer Use Agent contributors
"""Independent closed diagnostic filter contract checks."""

import importlib.util
from pathlib import Path
from types import ModuleType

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


def line(case: str = "valid", stage: str = "begin", number: str = "0") -> str:
    return f"whisper_check case={case} stage={stage} elapsed_ms={number}"


@pytest.mark.parametrize(
    "case",
    [
        "exit",
        "valid",
        "limit256",
        "limit257",
        "overflow",
        "invalid",
        "control",
        "empty",
        "cancel",
        "restart",
        "suite",
    ],
)
@pytest.mark.parametrize(
    "stage",
    [
        "begin",
        "complete",
        "helper_ready",
        "stop_requested",
        "cleanup_complete",
        "accepted",
    ],
)
@pytest.mark.parametrize("number", ["0", "1", "60000"])
def test_closed_values(case: str, stage: str, number: str) -> None:
    value = line(case, stage, number)
    assert load_runner().closed_markers((value + "\n").encode()) == [value]


@pytest.mark.parametrize(
    "number",
    [
        "-1",
        "+1",
        "00",
        "01",
        "60001",
        "99999",
        "100000",
        "1.0",
        "NaN",
        "true",
        "9" * 5000,
    ],
)
def test_invalid_numbers(number: str) -> None:
    assert load_runner().closed_markers((line(number=number) + "\n").encode()) == []


@pytest.mark.parametrize(
    "value",
    [
        b"",
        b"secret-canary\n",
        b"\xff\n",
        (line() + "\r\n").encode(),
        (line() + " extra=secret-canary\n").encode(),
        (" " + line() + "\n").encode(),
        (line() + " \n").encode(),
        (line(case="secret-canary") + "\n").encode(),
        (line(stage="unknown") + "\n").encode(),
        line().encode(),
    ],
)
def test_rejects_noncanonical_data(value: bytes) -> None:
    assert load_runner().closed_markers(value) == []


def test_window_and_last32_complete_lines() -> None:
    module = load_runner()
    values = [line(number=str(n)) for n in range(40)]
    assert module.closed_markers(("\n".join(values) + "\n").encode()) == values[-32:]
    marker = (line() + "\n").encode()
    prefix = b"x" * (65536 - len(marker) - 1) + b"\n"
    assert module.closed_markers(prefix + marker) == [line()]
    assert module.closed_markers(prefix + b"x" + marker) == []
    assert module.closed_markers(b"x" * 65536 + b"\n" + marker) == []
    assert module.closed_markers(marker + b"raw-secret\n" + marker[:-1]) == [line()]
