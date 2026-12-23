# Copyright 2026 Computer Use Agent contributors
"""Shutdown must retain a real readonly MCP request through its native worker."""

import asyncio
import json
import os
import pty
import runpy
import signal
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

_TESTS = Path(__file__).parent
_HELPERS = runpy.run_path(str(_TESTS / "test_window_picker_stdio.py"))
_MEMORY = runpy.run_path(str(_TESTS.parent / "manual/window_picker_smoke.py"))
_STAND = _TESTS.parent / "fixtures/window_picker_stand.py"
_EXIT = 143
_FDS = 2


def wait_file(path: Path) -> None:
    deadline = time.monotonic() + 5
    while not path.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError
        time.sleep(0.01)


async def select_target(session: ClientSession, master: int) -> None:
    initializing = asyncio.create_task(session.initialize())
    for phase in ("APP", "WINDOW", "CONFIRM"):
        answer = await asyncio.to_thread(_HELPERS["prompt"], master, phase)
        assert not initializing.done()
        os.write(master, answer)
    await initializing


def check_cleanup(
    counter: Path, slave: int, original: object, dummy_code: int | None
) -> int:
    _HELPERS["check_counter"](counter, serving=True)
    data = json.loads(counter.read_text())
    assert data["owners_closed"] is True
    assert data["fd_count"] == _FDS
    assert counter.with_suffix(".closed").exists()
    assert _HELPERS["_settings"](slave) == original
    assert dummy_code is None
    assert type(data["writes"]) is int
    return int(data["writes"])


@pytest.mark.parametrize("outcome", ["success", "error"])
def test_sigterm_retains_readonly_worker_without_late_success(
    tmp_path: Path, outcome: str
) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = _HELPERS["_settings"](slave)
        counter = tmp_path / "count"
        summary: dict[str, object] = {
            "stage": "startup",
            "status": "failed",
            "responses": 0,
            "writes": None,
            "cleanup": "not_observed",
            "exit_code": None,
        }
        dummy = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "import time; time.sleep(60)"
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                str(_STAND),
                os.ttyname(slave),
                str(counter),
                "readonly_read_gate_" + outcome,
                str(dummy.pid),
            ],
        )
        try:
            with (
                _MEMORY["error_pipe"]() as (errors, output),
                _HELPERS["_handles"]() as owned,
            ):
                async with (
                    asyncio.timeout(20),
                    stdio_client(parameters, errlog=errors) as (reader, writer),
                ):
                    async with ClientSession(reader, writer) as session:
                        summary["stage"] = "select"
                        await select_target(session, master)
                        assert len(owned) == 1
                        pending = asyncio.create_task(
                            session.call_tool("observe_window", {})
                        )
                        await asyncio.to_thread(
                            wait_file, counter.with_suffix(".reading")
                        )
                        summary["stage"] = "read_entered"
                        os.kill(owned[0].pid, signal.SIGTERM)
                        await asyncio.to_thread(
                            wait_file, counter.with_suffix(".stopping")
                        )
                        summary["stage"] = "stopping"
                        assert owned[0].returncode is None
                        assert not counter.with_suffix(".closed").exists()
                        os.kill(owned[0].pid, signal.SIGTERM)
                        counter.with_suffix(".release").touch()
                        summary["stage"] = "worker_released"
                        results = await asyncio.gather(pending, return_exceptions=True)
                        result = results[0]
                        assert (
                            not isinstance(result, types.CallToolResult)
                            or result.isError
                        )
                        summary["responses"] = int(
                            isinstance(result, types.CallToolResult)
                        )
                    async with asyncio.timeout(5):
                        code = await owned[0].wait()
                    summary.update(stage="process_exited", exit_code=code)
                    assert code == _EXIT
            assert bytes(output) == b"window_picker_cancelled\n"
            summary["cleanup"] = "failed"
            summary["writes"] = check_cleanup(
                counter, slave, original, dummy.returncode
            )
            summary.update(stage="complete", status="passed", cleanup="passed")
        finally:
            counter.with_suffix(".release").touch()
            if dummy.returncode is None:
                dummy.terminate()
            await dummy.wait()
            os.close(master)
            os.close(slave)
            (tmp_path / "readonly-diagnostic.json").write_text(json.dumps(summary))

    asyncio.run(run())
