# Copyright 2026 Computer Use Agent contributors
"""Exercise real production entrypoints without model or native GUI access."""

import asyncio
import json
import os
import pty
import re
import select
import signal
import sys
import termios
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO, cast
from unittest.mock import patch

import mcp.client.stdio as sdk_stdio
import pytest
from anyio.abc import Process
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

_FIXTURES = Path(__file__).parents[1] / "fixtures"
_MAX_PROMPT = 4096
_TERM_EXIT = 143
_KINDS = [
    "demo",
    "macos_cli",
    "window_cli",
    "selected_checkbox_cli",
    "checkbox_review_cli",
    "checkbox_picker_cli",
]
_Factory = Callable[
    [str, list[str], dict[str, str] | None, TextIO, Path | str | None],
    Awaitable[Process],
]


@contextmanager
def handles() -> Iterator[list[Process]]:
    original = cast("_Factory", sdk_stdio._create_platform_compatible_process)  # noqa: SLF001 -- observe actual SDK-owned process.
    owned: list[Process] = []

    async def create(
        command: str,
        args: list[str],
        env: dict[str, str] | None = None,
        errlog: TextIO = sys.stderr,
        cwd: Path | str | None = None,
    ) -> Process:
        value = await original(command, args, env, errlog, cwd)
        owned.append(value)
        return value

    with patch.object(sdk_stdio, "_create_platform_compatible_process", create):
        yield owned


def settings(fd: int) -> list[object]:
    value = termios.tcgetattr(fd)
    if sys.platform == "darwin":
        value[3] &= ~termios.PENDIN
    return value


def prompt(fd: int, *, confirm: bool) -> bytes:
    raw = bytearray()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], max(0, deadline - time.monotonic()))
        assert ready
        raw.extend(os.read(fd, 2048))
        assert len(raw) <= _MAX_PROMPT
        assert b"SECRET" not in raw
        if not confirm and b"Reply PICK N" in raw and raw.endswith(b"> "):
            return b"PICK 0\n"
        match = re.search(rb"CONFIRM ([0-9a-f-]{36})", raw)
        if confirm and match and raw.endswith(b"> "):
            return match.group(0) + b"\n"
    raise TimeoutError


async def select_target(kind: str, master: int) -> None:
    if kind == "checkbox_picker_cli":
        os.write(master, await asyncio.to_thread(prompt, master, confirm=False))
    if kind in {"checkbox_picker_cli", "checkbox_review_cli"}:
        os.write(master, await asyncio.to_thread(prompt, master, confirm=True))


async def wait_file(path: Path) -> None:
    def wait() -> None:
        deadline = time.monotonic() + 5
        while not path.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError
            time.sleep(0.01)

    await asyncio.to_thread(wait)


def app_executable(root: Path) -> Path:
    app = root / "owned-app"
    app.write_text(
        "#!" + sys.executable + "\n"
        "import os,sys,time\n"
        "from pathlib import Path\n"
        "Path(__file__).with_suffix('.pid').write_text(str(os.getpid()))\n"
        "if '--state-file' in sys.argv:\n"
        " Path(sys.argv[sys.argv.index('--state-file')+1]).touch()\n"
        "while True: time.sleep(1)\n"
    )
    app.chmod(0o700)
    return app


async def five_calls(session: ClientSession) -> None:
    refs: dict[str, object] = {}
    for index in range(5):
        name = "observe" if index % 2 == 0 else "set_checked"
        result = await session.call_tool(name, {} if name == "observe" else refs)
        assert not result.isError
        data = result.structuredContent
        assert data is not None
        if name == "observe":
            refs = {key: data[key] for key in ("snapshot_id", "element_id")}
            refs["desired"] = True
        else:
            assert data["reason"] == ("confirmed" if index == 1 else "already_set")


def check_counter(counter: Path, kind: str) -> None:
    data = json.loads(counter.read_text())
    expected_fds = 2 if kind in {"checkbox_review_cli", "checkbox_picker_cli"} else 1
    assert data["fd_count"] == expected_fds
    assert data["sibling_writes"] == 0
    if kind in {
        "selected_checkbox_cli",
        "checkbox_review_cli",
        "checkbox_picker_cli",
    }:
        assert data["selected_writes"] == 1


@pytest.mark.parametrize("kind", _KINDS)
@pytest.mark.parametrize("shutdown", ["eof", "term"])
def test_entrypoint_shutdown(tmp_path: Path, kind: str, shutdown: str) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = settings(slave)
        counter = tmp_path / "counter"
        app = app_executable(tmp_path)
        dummy = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "import time; time.sleep(60)"
        )
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                str(_FIXTURES / "production_shutdown_stand.py"),
                kind,
                os.ttyname(slave),
                str(counter),
                "normal",
                str(app),
                str(dummy.pid),
            ],
        )
        try:
            with (tmp_path / "stderr").open("w+") as errors, handles() as owned:
                async with (
                    asyncio.timeout(20),
                    stdio_client(parameters, errlog=errors) as (reader, writer),
                ):
                    await select_target(kind, master)
                    async with ClientSession(reader, writer) as session:
                        await session.initialize()
                        if kind == "window_cli":
                            result = await session.call_tool("observe_window", {})
                            assert not result.isError
                        else:
                            await five_calls(session)
                    assert len(owned) == 1
                    process = owned[0]
                    assert process.stdin is not None
                    if shutdown == "eof":
                        await process.stdin.aclose()
                    else:
                        os.kill(process.pid, signal.SIGTERM)
                    async with asyncio.timeout(2):
                        code = await process.wait()
                    assert code == (0 if shutdown == "eof" else _TERM_EXIT)
                errors.seek(0)
                output = errors.read()
                assert "SECRET" not in output
                assert "Traceback" not in output
            assert counter.with_suffix(".closed").is_file()
            check_counter(counter, kind)
            assert settings(slave) == original
            assert dummy.returncode is None
            if kind == "macos_cli":
                assert counter.with_suffix(".writes").read_text() == "1"
                with pytest.raises(ProcessLookupError):
                    os.kill(int(app.with_suffix(".pid").read_text()), 0)
        finally:
            if dummy.returncode is None:
                dummy.terminate()
            await dummy.wait()
            os.close(master)
            os.close(slave)

    asyncio.run(run())


@pytest.mark.parametrize("phase", ["pick", "confirm"])
def test_sigterm_interrupts_prompt(tmp_path: Path, phase: str) -> None:
    async def run() -> None:
        master, slave = pty.openpty()
        original = settings(slave)
        counter = tmp_path / "counter"
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(_FIXTURES / "production_shutdown_stand.py"),
            "checkbox_picker_cli",
            os.ttyname(slave),
            str(counter),
            "normal",
            "unused",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            reply = await asyncio.to_thread(prompt, master, confirm=False)
            if phase == "confirm":
                os.write(master, reply)
                await asyncio.to_thread(prompt, master, confirm=True)
            process.terminate()
            async with asyncio.timeout(2):
                await process.wait()
            assert process.returncode == _TERM_EXIT
            assert process.stdout is not None
            assert process.stderr is not None
            assert await process.stdout.read() == b""
            assert b"Traceback" not in await process.stderr.read()
            assert counter.with_suffix(".closed").exists()
            assert json.loads(counter.read_text())["selected_writes"] == 0
            assert settings(slave) == original
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
            os.close(master)
            os.close(slave)

    asyncio.run(run())


def test_sigterm_retains_initializing_worker(tmp_path: Path) -> None:
    async def run() -> None:
        root = tmp_path / "counter"
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(_FIXTURES / "production_shutdown_stand.py"),
            "selected_checkbox_cli",
            "unused",
            str(root),
            "initialize_gate",
            "unused",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            await wait_file(root.with_suffix(".blocked"))
            process.terminate()
            await asyncio.sleep(0.05)
            process.terminate()
            await asyncio.sleep(0.05)
            assert process.returncode is None
            assert not root.with_suffix(".closed").exists()
            root.with_suffix(".release").touch()
            async with asyncio.timeout(2):
                await process.wait()
            assert process.returncode == _TERM_EXIT
            assert root.with_suffix(".closed").exists()
            assert json.loads(root.read_text())["selected_writes"] == 0
        finally:
            root.with_suffix(".release").touch()
            if process.returncode is None:
                process.kill()
                await process.wait()

    asyncio.run(run())


@pytest.mark.parametrize(
    "mode", ["write_gate", "cleanup_gate", "cleanup_error", "kill"]
)
def test_signal_during_work_or_failed_cleanup(tmp_path: Path, mode: str) -> None:
    async def run() -> None:
        counter = tmp_path / "counter"
        parameters = StdioServerParameters(
            command=sys.executable,
            args=[
                str(_FIXTURES / "production_shutdown_stand.py"),
                "selected_checkbox_cli",
                "unused",
                str(counter),
                mode,
                "unused",
            ],
        )
        with (tmp_path / "stderr").open("w+") as errors, handles() as owned:
            async with (
                asyncio.timeout(20),
                stdio_client(parameters, errlog=errors) as (reader, writer),
            ):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    if mode == "write_gate":
                        observed = await session.call_tool("observe", {})
                        assert observed.structuredContent is not None
                        data = observed.structuredContent
                        arguments = {
                            key: data[key] for key in ("snapshot_id", "element_id")
                        }
                        arguments["desired"] = True
                        pending = asyncio.create_task(
                            session.call_tool("set_checked", arguments)
                        )
                        await wait_file(counter.with_suffix(".blocked"))
                        os.kill(owned[0].pid, signal.SIGTERM)
                        await asyncio.sleep(0.05)
                        os.kill(owned[0].pid, signal.SIGTERM)
                        assert owned[0].returncode is None
                        assert not counter.with_suffix(".closed").exists()
                        counter.with_suffix(".release").touch()
                        pending.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await pending
                    else:
                        await five_calls(session)
                process = owned[0]
                if mode != "write_gate":
                    os.kill(
                        process.pid,
                        signal.SIGKILL if mode == "kill" else signal.SIGTERM,
                    )
                if mode == "cleanup_gate":
                    await wait_file(counter.with_suffix(".blocked"))
                    os.kill(process.pid, signal.SIGTERM)
                    assert process.returncode is None
                    assert not counter.with_suffix(".closed").exists()
                    counter.with_suffix(".release").touch()
                async with asyncio.timeout(2):
                    code = await process.wait()
                expected = (
                    -signal.SIGKILL
                    if mode == "kill"
                    else 1
                    if mode == "cleanup_error"
                    else _TERM_EXIT
                )
                assert code == expected
            errors.seek(0)
            output = errors.read()
            assert "SECRET" not in output
            assert "Traceback" not in output
        assert counter.with_suffix(".writes").read_text() == "1"
        if mode in {"cleanup_error", "kill"}:
            assert not counter.with_suffix(".closed").exists()
        else:
            assert counter.with_suffix(".closed").exists()
            assert json.loads(counter.read_text())["selected_writes"] == 1

    asyncio.run(run())
