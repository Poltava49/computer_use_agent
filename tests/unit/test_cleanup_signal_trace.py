# Copyright 2026 Computer Use Agent contributors
"""Independent checks of the test-only cleanup signal trace."""

from __future__ import annotations

import errno
import importlib.util
import json
import signal
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from types import ModuleType


def load_helper() -> ModuleType:
    path = Path(__file__).parents[1] / "manual" / "cleanup_signal_trace.py"
    spec = importlib.util.spec_from_file_location("cleanup_signal_trace_unit", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_success_forwarding(capsys: pytest.CaptureFixture[str]) -> None:
    calls: list[tuple[int, int]] = []

    def delegate(pid: int, sig: int) -> None:
        calls.append((pid, sig))

    trace = load_helper().CleanupSignalTrace(delegate)
    assert trace(314159, signal.SIGTERM) is None
    assert trace(271828, signal.SIGKILL) is None
    assert calls == [(314159, signal.SIGTERM), (271828, signal.SIGKILL)]
    assert trace.records == [
        {"signal": "term", "result": "ok", "errno": None},
        {"signal": "kill", "result": "ok", "errno": None},
    ]
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize(
    ("number", "result"),
    [
        (errno.ESRCH, "esrch"),
        (errno.EPERM, "permission"),
        (errno.EACCES, "permission"),
        (errno.EIO, "other"),
        (None, "other"),
    ],
)
def test_oserror_classification(number: int | None, result: str) -> None:
    failure = OSError(number, "PRIVATE_MESSAGE", "/PRIVATE_PATH")
    calls: list[tuple[int, int]] = []

    def delegate(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        raise failure

    trace = load_helper().CleanupSignalTrace(delegate)
    with pytest.raises(OSError, match="PRIVATE_MESSAGE") as caught:
        trace(424242, signal.SIGKILL)
    assert caught.value is failure
    assert calls == [(424242, signal.SIGKILL)]
    assert trace.records == [{"signal": "kill", "result": result, "errno": number}]


def test_unexpected_exception() -> None:
    failure = ValueError("PRIVATE_VALUE")

    def delegate(pid: int, sig: int) -> None:
        assert (pid, sig) == (424242, signal.SIGTERM)
        raise failure

    trace = load_helper().CleanupSignalTrace(delegate)
    with pytest.raises(ValueError, match="PRIVATE_VALUE") as caught:
        trace(424242, signal.SIGTERM)
    assert caught.value is failure
    assert trace.records == []


def test_bounded_trace() -> None:
    calls: list[tuple[int, int]] = []
    failure = OSError(errno.ESRCH, "PRIVATE_ESRCH")

    def delegate(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if len(calls) == 1:
            raise failure

    trace = load_helper().CleanupSignalTrace(delegate)
    with pytest.raises(OSError, match="PRIVATE_ESRCH") as caught:
        trace(111111, signal.SIGTERM)
    assert caught.value is failure
    for pid in (222222, 333333, 444444):
        assert trace(pid, signal.SIGKILL) is None
    assert calls == [
        (111111, signal.SIGTERM),
        (222222, signal.SIGKILL),
        (333333, signal.SIGKILL),
        (444444, signal.SIGKILL),
    ]
    assert trace.records == [
        {"signal": "term", "result": "esrch", "errno": errno.ESRCH},
        {"signal": "kill", "result": "ok", "errno": None},
    ]
    copy = trace.records
    copy[0]["result"] = "MUTATED"
    copy.append({"unexpected": "MUTATED"})
    assert trace.records == [
        {"signal": "term", "result": "esrch", "errno": errno.ESRCH},
        {"signal": "kill", "result": "ok", "errno": None},
    ]


def test_privacy_and_overflow_failure(capsys: pytest.CaptureFixture[str]) -> None:
    canary = "PRIVATE_CANARY_" + "Z" * 10000
    failure = OSError(errno.EPERM, canary, "/PRIVATE_PATH/" + canary)
    calls: list[tuple[int, int]] = []

    def delegate(pid: int, sig: int) -> None:
        calls.append((pid, sig))
        if len(calls) > 1:
            raise failure

    trace = load_helper().CleanupSignalTrace(delegate)
    trace(987654321, signal.SIGTERM)
    for _ in range(2):
        with pytest.raises(OSError, match="PRIVATE_CANARY_") as caught:
            trace(123456789, signal.SIGKILL)
        assert caught.value is failure
    assert calls == [
        (987654321, signal.SIGTERM),
        (123456789, signal.SIGKILL),
        (123456789, signal.SIGKILL),
    ]
    assert trace.records == [
        {"signal": "term", "result": "ok", "errno": None},
        {"signal": "kill", "result": "permission", "errno": errno.EPERM},
    ]
    encoded = json.dumps(trace.records, sort_keys=True)
    message = str(trace.records)
    for private in (canary, "PRIVATE_PATH", "987654321", "123456789"):
        assert private not in encoded
        assert private not in message
    for record in trace.records:
        assert set(record) == {"signal", "result", "errno"}
        assert record["signal"] in {"term", "kill"}
        assert record["result"] in {"ok", "esrch", "permission", "other"}
        assert record["errno"] is None or type(record["errno"]) is int
    assert capsys.readouterr() == ("", "")
