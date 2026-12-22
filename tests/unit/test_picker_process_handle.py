# Copyright 2026 Computer Use Agent contributors
"""Regress dead-group EPERM without treating permission failures as exit."""

import asyncio
import runpy
import signal
from pathlib import Path

import pytest

_FAKE = Path(__file__).parents[1] / "fixtures/codex_picker_fake.py"


@pytest.mark.parametrize("force", [False, True])
def test_owned_wait_does_not_probe_dead_process_group(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, force: bool
) -> None:
    module = runpy.run_path(str(_FAKE))
    signals: list[tuple[int, int]] = []
    waited: list[bool] = []
    (tmp_path / "mcp.pid").write_text("42")

    class Process:
        pid = 42

        async def wait(self) -> int:
            waited.append(True)
            return -signal.SIGKILL if force else 0

    def send(pid: int, sig: int) -> None:
        if sig == 0:
            message = "dead_group_permission_denied"
            raise PermissionError(message)
        signals.append((pid, sig))

    monkeypatch.setattr(module["os"], "killpg", send)
    monkeypatch.setattr(module["os"], "getpgid", lambda pid: pid)
    asyncio.run(module["signal_mcp"](tmp_path, Process(), force=force))
    assert signals == [(42, signal.SIGKILL if force else signal.SIGTERM)]
    assert waited == [True]
