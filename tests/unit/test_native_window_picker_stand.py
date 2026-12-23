# Copyright 2026 Computer Use Agent contributors
"""Portable checks for the live operator's native ownership fence."""

import importlib.util
from pathlib import Path

import pytest

from computer_use_agent.window_picker_contracts import Application

_RESULT = 7
_SPEC = importlib.util.spec_from_file_location(
    "native_stand", Path(__file__).parents[1] / "fixtures/native_window_picker_stand.py"
)
assert _SPEC is not None
assert _SPEC.loader is not None
_STAND = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_STAND)


class Fake:
    def __init__(self) -> None:
        self.apps: tuple[Application, ...] = (
            Application(99, "same"),
            Application(42, "same"),
        )
        self.generation = (1, 2)
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def applications(self) -> tuple[Application, ...]:
        return self.apps

    def incarnation(self, _pid: int) -> tuple[int, int]:
        return self.generation

    def text(self, _ref: int) -> str:
        return "label"

    def call(self, name: str, *args: object) -> int:
        self.calls.append((name, args))
        return 7


def test_guard_preserves_tuple_and_uses_pid_not_labels() -> None:
    api = Fake()
    published: list[int] = []
    guard = _STAND.GuardAPI(api, 42, published.append)
    assert guard.applications() is api.apps
    assert published == [1]
    api.apps = tuple(reversed(api.apps))
    assert guard.applications() is api.apps
    assert published == [1, 0]
    assert guard.call("AXUIElementCreateApplication", 42) == _RESULT
    assert guard.own_app_guard is True
    assert guard.create_calls == 1
    assert guard.text(1) == "label"


@pytest.mark.parametrize("pids", [[], [99], [42, 42]])
def test_guard_refuses_absent_or_duplicate_owned_process(pids: list[int]) -> None:
    api = Fake()
    api.apps = tuple(Application(pid, "same") for pid in pids)
    guard = _STAND.GuardAPI(api, 42, lambda _: None)
    with pytest.raises(ValueError, match="owned_app_missing"):
        guard.applications()
    assert api.calls == []


@pytest.mark.parametrize("pid", [99, True, "42"])
def test_guard_blocks_foreign_or_noncanonical_pid(pid: object) -> None:
    api = Fake()
    guard = _STAND.GuardAPI(api, 42, lambda _: None)
    with pytest.raises(ValueError, match="foreign_app"):
        guard.call("AXUIElementCreateApplication", pid)
    assert api.calls == []


def test_guard_refuses_reused_pid() -> None:
    api = Fake()
    guard = _STAND.GuardAPI(api, 42, lambda _: None)
    api.generation = (3, 4)
    with pytest.raises(ValueError, match="foreign_app"):
        guard.call("AXUIElementCreateApplication", 42)
    assert api.calls == []


@pytest.mark.parametrize(
    "name", ["AXUIElementSetAttributeValue", "AXUIElementPerformAction"]
)
def test_guard_blocks_writes_without_forwarding(name: str) -> None:
    api = Fake()
    guard = _STAND.GuardAPI(api, 42, lambda _: None)
    with pytest.raises(ValueError, match="forbidden_action"):
        guard.call(name, 1)
    assert api.calls == []
    assert guard.forbidden_calls == 1


def test_failed_close_remains_sticky(tmp_path: Path) -> None:
    class Owner:
        def __init__(self) -> None:
            self.first = True

        def close(self) -> None:
            if self.first:
                self.first = False
                message = "close_failed"
                raise OSError(message)

    harness = _STAND.Harness("unused", tmp_path / "receipt", 42)
    owner = harness.track(Owner())
    with pytest.raises(OSError, match="close_failed"):
        owner.close()
    owner.close()
    assert harness.receipts == [False]
    harness.stack.close()


@pytest.mark.parametrize("already_owned", [True, False])
def test_ensure_session_preserves_or_establishes_isolation(
    monkeypatch: pytest.MonkeyPatch, *, already_owned: bool
) -> None:
    calls: list[bool] = []
    owner = [42 if already_owned else 99]
    monkeypatch.setattr(_STAND.os, "getpid", lambda: 42)
    monkeypatch.setattr(_STAND.os, "getsid", lambda _: owner[0])

    def establish() -> None:
        calls.append(True)
        owner[0] = 42

    monkeypatch.setattr(_STAND.os, "setsid", establish)
    _STAND.ensure_session()
    assert calls == ([] if already_owned else [True])


def test_ensure_session_refuses_unestablished_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_STAND.os, "getpid", lambda: 42)
    monkeypatch.setattr(_STAND.os, "getsid", lambda _: 99)
    monkeypatch.setattr(_STAND.os, "setsid", lambda: None)
    with pytest.raises(ValueError, match="private_session_required"):
        _STAND.ensure_session()


def test_terminal_observation_already_released(tmp_path: Path) -> None:
    receipt = tmp_path / "receipt"
    receipt.with_suffix(".release").touch()
    _STAND.wait_for_release(receipt)


def test_terminal_observation_timeout_is_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter((0.0, 5.0))
    monkeypatch.setattr(_STAND.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(_STAND.time, "sleep", lambda _: pytest.fail("must not sleep"))
    with pytest.raises(TimeoutError, match="terminal_observation_timeout"):
        _STAND.wait_for_release(tmp_path / "receipt")
