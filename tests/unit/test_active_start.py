# Copyright 2026 Computer Use Agent contributors
"""Verify closed fixture evidence without live runner processes."""

from __future__ import annotations

import asyncio
import json
import os
import runpy
from pathlib import Path
from unittest.mock import patch

import pytest

_HELPER = Path(__file__).parents[1] / "fixtures" / "active_start.py"


def test_marker_observes_metadata_only(tmp_path: Path) -> None:
    marker = runpy.run_path(str(_HELPER))["marker"]
    regular = tmp_path / "fake-executions"
    regular.write_text("SECRET")
    link = tmp_path / "fake.active"
    link.symlink_to(regular)
    with (
        patch.object(Path, "open", side_effect=AssertionError),
        patch.object(os, "open", side_effect=AssertionError),
    ):
        assert marker(regular) == "present"
        assert marker(link) == marker(tmp_path) == "unknown"
        assert marker(tmp_path / "missing") == "absent"
        with patch.object(Path, "lstat", side_effect=PermissionError("SECRET")):
            assert marker(regular) == "unknown"


def test_cleanup_has_one_bounded_read(tmp_path: Path) -> None:
    cleanup = runpy.run_path(str(_HELPER))["cleanup"]
    state = tmp_path / "state.json"
    assert cleanup(tmp_path) == "unknown"
    other = tmp_path / "other"
    other.write_text('{"cleanup":"complete"}')
    state.symlink_to(other)
    with patch.object(os, "open", side_effect=AssertionError):
        assert cleanup(tmp_path) == "unknown"
    state.unlink()
    for data, expected in [
        ('{"cleanup":"complete"}'.ljust(4096), "complete"),
        ('{"cleanup":"failed"}', "failed"),
        ('{"cleanup":"complete"}'.ljust(4097), "unknown"),
        ('{"cleanup":"SECRET"}', "unknown"),
        ("[]", "unknown"),
        ("malformed", "unknown"),
    ]:
        state.write_text(data)
        with patch.object(os, "read", wraps=os.read) as read:
            assert cleanup(tmp_path) == expected
            read.assert_called_once()
            assert read.call_args.args[1:] == (4097,)
    with patch.object(os, "read", side_effect=PermissionError("SECRET")):
        assert cleanup(tmp_path) == "unknown"


def trigger(primary: str, deadline: asyncio.Timeout, active: Path) -> None:
    if primary == "deadline":
        deadline.reschedule(asyncio.get_running_loop().time())
    elif primary == "cancelled":
        owner = asyncio.current_task()
        assert owner
        asyncio.get_running_loop().call_soon(owner.cancel)
    elif primary == "ready":
        active.touch()
    elif primary == "error":
        active.mkdir()


@pytest.mark.parametrize(
    ("primary", "unwind", "cleanup", "exception"),
    [
        ("ready", "returned", "failed", AssertionError),
        ("early_done", "returned", "unknown", AssertionError),
        ("error", "cancelled", "failed", OSError),
        ("cancelled", "error", "complete", asyncio.CancelledError),
        ("deadline", "error", "unknown", TimeoutError),
    ],
)
def test_gated_start(
    tmp_path: Path,
    primary: str,
    unwind: str,
    cleanup: str,
    exception: type[BaseException],
) -> None:
    probe = runpy.run_path(str(_HELPER))["Probe"](tmp_path)
    started = asyncio.Event()
    owner: asyncio.Task[None] | None = None
    active = tmp_path / "fake.active"
    execution = tmp_path / "fake-executions"
    execution.write_text("SECRET")

    async def runner() -> str:
        started.set()
        if primary == "early_done":
            return "finished"
        try:
            await asyncio.Event().wait()
            raise AssertionError
        except asyncio.CancelledError:
            assert probe.snapshot is not None
            if primary == "cancelled":
                assert owner is not None
                owner.cancel()
                await asyncio.sleep(0)

            execution.unlink()
            if not active.exists():
                active.touch()
            if cleanup != "unknown":
                (tmp_path / "state.json").write_text(json.dumps({"cleanup": cleanup}))
            if unwind == "error":
                msg = "SECRET"
                raise RuntimeError(msg) from None
            if unwind == "cancelled":
                raise
            return "cancelled"

    async def run() -> None:
        nonlocal owner
        owner = asyncio.current_task()
        task = asyncio.create_task(runner())
        await started.wait()
        with probe.annotate():
            async with asyncio.timeout(None) as deadline:
                trigger(primary, deadline, active)
                assert await probe.cancel(task, deadline) == "cancelled"
                assert cleanup == "complete"

    with pytest.raises(exception) as caught:
        asyncio.run(run())
    (note,) = caught.value.__notes__
    assert json.loads(note) == {
        "primary": primary,
        "task_done": primary == "early_done",
        "execution": "present",
        "mcp": "absent",
        "active": {"ready": "present", "error": "unknown"}.get(primary, "absent"),
        "unwind": unwind,
        "cleanup": cleanup,
    }


@pytest.mark.parametrize(
    "raw",
    [
        '{"cleanup":"complete","x":NaN}',
        '{"cleanup":"failed","cleanup":"complete"}',
    ],
)
def test_invalid_cleanup_is_unknown(tmp_path: Path, raw: str) -> None:
    cleanup = runpy.run_path(str(_HELPER))["cleanup"]
    (tmp_path / "state.json").write_text(raw)
    assert cleanup(tmp_path) == "unknown"


def test_external_cancel_during_observation_error(tmp_path: Path) -> None:
    probe = runpy.run_path(str(_HELPER))["Probe"](tmp_path)
    (tmp_path / "fake.active").mkdir()

    async def run() -> None:
        owner = asyncio.current_task()
        assert owner is not None
        started = asyncio.Event()

        async def runner() -> str:
            started.set()
            try:
                await asyncio.Event().wait()
                raise AssertionError
            finally:
                owner.cancel()
                await asyncio.sleep(0)

        task = asyncio.create_task(runner())
        await started.wait()
        with probe.annotate():
            async with asyncio.timeout(15) as deadline:
                await probe.cancel(task, deadline)

    with pytest.raises(asyncio.CancelledError) as caught:
        asyncio.run(run())
    (note,) = caught.value.__notes__
    assert json.loads(note)["primary"] == "error"
    assert json.loads(note)["unwind"] == "cancelled"
