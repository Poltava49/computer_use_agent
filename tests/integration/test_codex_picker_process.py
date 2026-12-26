# Copyright 2026 Computer Use Agent contributors
"""Exercise the complete runner boundary without model or native GUI access."""

import asyncio
import errno
import importlib.util
import json
import os
import runpy
import sys
from contextlib import nullcontext
from pathlib import Path
from types import ModuleType

import pytest

_TESTS = Path(__file__).parents[1]
_STEPS = 5


def load_runner() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "codex_picker_smoke", _TESTS / "manual" / "codex_picker_smoke.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def executable(root: Path, name: str, fixture: str) -> Path:
    path = root / name
    path.write_text(
        "#!" + sys.executable + "\n"
        "import runpy\n"
        "runpy.run_path("
        + repr(str(_TESTS / "fixtures" / fixture))
        + ", run_name='__main__')\n"
    )
    path.chmod(0o700)
    return path


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("normal", "passed"),
        ("terminate", "passed"),
        ("kill", "cleanup_failed"),
        ("quota", "quota_exhausted"),
        ("auth", "auth_required"),
        ("partial_quota", "quota_exhausted"),
        ("counter", "invalid_counter"),
        ("bad_counter", "invalid_counter"),
        ("evidence", "invalid_evidence"),
    ],
)
def test_offline_codex_picker_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, expected: str
) -> None:
    module = load_runner()
    codex = executable(tmp_path, "codex", "codex_picker_fake.py")
    app = executable(tmp_path, "app", "codex_picker_app_fake.py")
    (tmp_path / "fake-mode").write_text(mode)
    support = module.load_support()
    monkeypatch.setattr(module, "load_support", lambda: support)
    monkeypatch.setattr(module.shutil, "which", lambda _: str(codex))
    status = asyncio.run(
        module.run(app, model="offline", effort="medium", root=tmp_path)
    )
    assert status == expected
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["status"] == expected
    assert state["cleanup"] == ("failed" if mode == "kill" else "complete")
    assert state["retry_allowed"] is False
    assert "SECRET" not in json.dumps(state)
    assert (tmp_path / "fake-executions").read_text() == "exec\n"
    pid_path = tmp_path / "fixture.pid"
    assert pid_path.is_file()
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_path.read_text()), 0)
    diagnostic = json.loads((tmp_path / "diagnostics.json").read_text())
    assert "SECRET" not in json.dumps(diagnostic)
    assert not list(tmp_path.rglob("*.log"))
    if mode == "kill":
        assert state["accepted_steps"] == _STEPS
        assert state["pending_calls"] == 0
        assert not (tmp_path / "picker.closed").exists()
        counter = json.loads((tmp_path / "fixture.json").read_text())
        assert counter["selected_writes"] == 1
        assert counter["sibling_writes"] == 0
        assert counter["forbidden_actions"] == 0
    if mode == "partial_quota":
        assert state["accepted_steps"] == 1
        assert state["pending_calls"] == 0
    if mode in {"normal", "terminate", "counter", "bad_counter", "evidence"}:
        assert diagnostic["accepted_steps"] == _STEPS
        assert (tmp_path / "phases").read_text() == "pick\nconfirm\n"
        assert (tmp_path / "picker.served").is_file()
        markers = list(tmp_path.glob("*.closed"))
        assert len(markers) == 1


@pytest.mark.parametrize("mode", ["waiting", "active", "partial"])
def test_repeated_cancel_cleans_processes_and_descriptors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    module = load_runner()
    support = module.load_support()
    codex = executable(tmp_path, "codex", "codex_picker_fake.py")
    app = executable(tmp_path, "app", "codex_picker_app_fake.py")
    (tmp_path / "fake-mode").write_text(mode)
    monkeypatch.setattr(module, "load_support", lambda: support)
    monkeypatch.setattr(module.shutil, "which", lambda _: str(codex))
    descriptors: list[int] = []
    original_open = os.openpty

    def openpty() -> tuple[int, int]:
        pair = original_open()
        descriptors.extend(pair)
        return pair

    monkeypatch.setattr(module.os, "openpty", openpty)

    probe = (
        runpy.run_path(str(_TESTS / "fixtures" / "active_start.py"))["Probe"](tmp_path)
        if mode == "active"
        else None
    )

    async def cancel() -> str:
        async with asyncio.timeout(15) as timeout:
            task = asyncio.create_task(
                module.run(app, model="offline", effort="medium", root=tmp_path)
            )
            if probe is not None:
                return str(await probe.cancel(task, timeout))
            try:
                while not (tmp_path / "fake.active").is_file():
                    assert not task.done()
                    await asyncio.sleep(0.01)
                task.cancel()
                await asyncio.sleep(0)
                task.cancel()
                return str(await task)
            finally:
                if not task.done():
                    task.cancel()
                    await task

    with probe.annotate() if probe is not None else nullcontext():
        assert asyncio.run(cancel()) == "cancelled"
        state = json.loads((tmp_path / "state.json").read_text())
        assert state["status"] == "cancelled"
        if mode == "partial":
            assert state["accepted_steps"] == 1
            assert state["pending_calls"] == 0
        assert state["retry_allowed"] is False
        assert state["cleanup"] == "complete"
        assert "SECRET" not in json.dumps(state)
        assert (tmp_path / "fake-executions").read_text() == "exec\n"
        for name in ("fixture.pid", "mcp.pid"):
            path = tmp_path / name
            if path.exists():
                with pytest.raises(ProcessLookupError):
                    os.kill(int(path.read_text()), 0)
        for fd in descriptors:
            with pytest.raises(OSError, match="Bad file descriptor") as stopped:
                os.fstat(fd)
            assert stopped.value.errno == errno.EBADF
