# Copyright 2026 Computer Use Agent contributors
"""Explicit native picker acceptance using an owned app and private controlling TTY."""

import argparse
import asyncio
import json
import os
import pty
import runpy
import select
import signal
import subprocess  # nosec B404 -- explicitly owned fixture only.
import sys
import tempfile
import termios
import threading
import time
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Never, TextIO, cast
from unittest.mock import patch
from uuid import UUID

import mcp.client.stdio as sdk
from anyio import EndOfStream
from anyio.abc import Process
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from computer_use_agent.macos import _worker
from computer_use_agent.macos_cli import _stop

_STAND = Path(__file__).parents[1] / "fixtures/native_window_picker_stand.py"
_HELPERS = runpy.run_path(str(Path(__file__).with_name("window_smoke.py")))
_snapshot = cast("Callable[[object], set[str]]", _HELPERS["validate_snapshot"])
_untouched = cast("Callable[[Path], bool]", _HELPERS["untouched"])
_MAX_PROMPT = 32768
_MAX_STATE = 4096
_MAX_APPS = 32
_MAX_WINDOWS = 64
_MAX_LABEL = 64
_UUID_VERSION = 4
_PROMPT_PARTS = 2
_WAIT = 5.0
_TERM = 143
_CASES = 3
_Factory = Callable[
    [str, list[str], dict[str, str] | None, TextIO, Path | str | None],
    Awaitable[Process],
]


def require(value: bool) -> None:  # noqa: FBT001 -- private assertion helper.
    if not value:
        message = "native_picker_validation_failed"
        raise ValueError(message)


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    require(len({key for key, _ in pairs}) == len(pairs))
    return dict(pairs)


def decode(raw: bytes) -> object:
    try:
        return json.loads(raw, object_pairs_hook=unique)
    except (ValueError, UnicodeError):
        message = "native_picker_validation_failed"
        raise ValueError(message) from None


def reply(raw: bytes, phase: str, index: int = 0) -> bytes:
    """Parse one current bounded prompt without trusting application labels."""
    require(0 < len(raw) <= _MAX_PROMPT and raw.isascii() and b"\x1b" not in raw)
    normalized = raw.replace(b"\r\n", b"\n")
    parts = normalized.split(b"\nReply ")
    require(len(parts) == _PROMPT_PARTS)
    value = cast("Any", decode(parts[0]))
    if phase in {"APP", "WINDOW"}:
        require(parts[1] == (phase + " N\n> ").encode())
        require(
            type(value) is list
            and 0 < len(value) <= (_MAX_APPS if phase == "APP" else _MAX_WINDOWS)
        )
        for ordinal, entry in enumerate(value):
            require(type(entry) is dict and set(entry) == {"index", "label"})
            require(type(entry["index"]) is int and entry["index"] == ordinal)
            require(
                type(entry["label"]) is str and 0 < len(entry["label"]) <= _MAX_LABEL
            )
        require(type(index) is int and 0 <= index < len(value))
        if phase == "WINDOW":
            require(len(value) == 1 and index == 0)
        return (phase + " " + str(index) + "\n").encode()
    require(phase == "CONFIRM" and type(value) is dict)
    require(set(value) == {"label", "challenge"})
    require(type(value["label"]) is str and 0 < len(value["label"]) <= _MAX_LABEL)
    challenge = value["challenge"]
    require(type(challenge) is str)
    challenge = cast("str", challenge)
    parsed = UUID(challenge)
    require(parsed.version == _UUID_VERSION and str(parsed) == challenge)
    command = "CONFIRM " + challenge
    require(parts[1] == (command + "\n> ").encode())
    return (command + "\n").encode()


def prompt(fd: int) -> bytes:
    deadline = time.monotonic() + _WAIT
    raw = bytearray()
    while time.monotonic() < deadline:
        ready, _, _ = select.select([fd], [], [], max(0, deadline - time.monotonic()))
        require(bool(ready))
        part = os.read(fd, 4096)
        require(bool(part))
        raw.extend(part)
        require(len(raw) <= _MAX_PROMPT)
        if raw.endswith(b"> "):
            return bytes(raw)
    raise TimeoutError


def bounded(path: Path) -> object:
    with path.open("rb") as stream:
        raw = stream.read(_MAX_STATE + 1)
    require(len(raw) <= _MAX_STATE)
    return decode(raw)


def own_index(path: Path) -> int:
    value = bounded(path.with_suffix(".app"))
    require(type(value) is dict and set(value) == {"index"})
    value = cast("dict[str, object]", value)
    index = value["index"]
    require(type(index) is int and 0 <= index < _MAX_APPS)
    return cast("int", index)


def settings(fd: int) -> list[object]:
    result = termios.tcgetattr(fd)
    if sys.platform == "darwin":
        result[3] &= ~termios.PENDIN
    return result


def receipt(path: Path, *, serving: bool, code: int) -> None:
    expected: dict[str, object] = {
        "own_app_guard": serving,
        "create_calls": int(serving),
        "forbidden_calls": 0,
        "owners_closed": True,
        "tty_closed": True,
        "fds_closed": True,
        "fd_count": 2 if serving else 1,
        "exit_code": code,
    }
    value = bounded(path)
    require(type(value) is dict and set(value) == set(expected))
    value = cast("dict[str, object]", value)
    for key, wanted in expected.items():
        require(type(value[key]) is type(wanted) and value[key] == wanted)
    require(path.with_suffix(".closed").is_file())


@contextmanager
def error_pipe() -> Iterator[tuple[TextIO, bytearray]]:
    """Drain stderr to bounded memory; overflow or incomplete draining fails."""
    readfd, writefd = os.pipe()
    writer = os.fdopen(writefd, "w")
    output = bytearray()
    stop, drained = threading.Event(), threading.Event()

    def read() -> None:
        try:
            while not stop.is_set():
                ready, _, _ = select.select([readfd], [], [], 0.1)
                if not ready:
                    continue
                part = os.read(readfd, _MAX_STATE)
                if not part:
                    drained.set()
                    return
                output.extend(part[: max(0, _MAX_STATE + 1 - len(output))])
        except (OSError, ValueError):
            stop.set()

    worker = threading.Thread(target=read)
    worker.start()
    try:
        yield writer, output
    finally:
        writer.close()
        worker.join(_WAIT)
        stop.set()
        worker.join()
        os.close(readfd)
        require(drained.is_set() and len(output) <= _MAX_STATE)


@contextmanager
def handles() -> Iterator[list[Process]]:
    original = cast("_Factory", sdk._create_platform_compatible_process)  # noqa: SLF001 -- observe actual SDK-owned process, never replace transport.
    owned: list[Process] = []

    async def create(
        command: str,
        args: list[str],
        env: dict[str, str] | None = None,
        errlog: TextIO = sys.stderr,
        cwd: Path | str | None = None,
    ) -> Process:
        child = await original(command, args, env, errlog, cwd)
        owned.append(child)
        return child

    with patch.object(sdk, "_create_platform_compatible_process", create):
        yield owned


async def snapshots(session: ClientSession) -> None:
    tools = await session.list_tools()
    require([tool.name for tool in tools.tools] == ["observe_window"])
    seen: set[str] = set()
    for _ in range(2):
        result = await session.call_tool("observe_window", {})
        require(not result.isError and result.structuredContent is not None)
        value = result.structuredContent
        current = _snapshot(value)
        require(not current & seen)
        seen.update(current)
        require(value is not None)
        if value is not None:
            require(b"PRIVATE" not in json.dumps(value).encode())
            require(value["truncated"] is False)
            require(
                {"window", "group", "button", "text_field", "checkbox"}
                <= {node["role"] for node in value["nodes"]}
            )


async def selection(
    session: ClientSession, master: int, counter: Path, app: subprocess.Popen[bytes]
) -> None:
    initializing = asyncio.create_task(session.initialize())
    try:
        for phase in ("APP", "WINDOW", "CONFIRM"):
            raw = await asyncio.to_thread(prompt, master)
            index = own_index(counter) if phase == "APP" else 0
            answer = reply(raw, phase, index)
            require(app.poll() is None and not initializing.done())
            require(os.write(master, answer) == len(answer))
        await initializing
        await snapshots(session)
    finally:
        if not initializing.done():
            initializing.cancel()
            await asyncio.gather(initializing, return_exceptions=True)


def wait_closed(path: Path) -> None:
    deadline = time.monotonic() + _WAIT
    while not path.with_suffix(".closed").is_file():
        require(time.monotonic() < deadline)
        time.sleep(0.01)


async def release(counter: Path, slave: int, original: list[object]) -> None:
    await asyncio.to_thread(wait_closed, counter)
    require(settings(slave) == original)
    await asyncio.to_thread(counter.with_suffix(".release").touch)


async def case(root: Path, app: subprocess.Popen[bytes], mode: str) -> None:
    master, slave = pty.openpty()
    original = settings(slave)
    counter = root / mode
    argv = [str(_STAND), os.ttyname(slave), str(counter), str(app.pid)]
    try:
        with error_pipe() as (errors, output), handles() as owned:
            parameters = StdioServerParameters(command=sys.executable, args=argv)
            async with stdio_client(parameters, errlog=errors) as (reader, writer):
                if mode == "prompt":
                    raw = await asyncio.to_thread(prompt, master)
                    reply(raw, "APP", own_index(counter))
                    require(app.poll() is None and len(owned) == 1)
                    os.kill(owned[0].pid, signal.SIGTERM)
                else:
                    async with ClientSession(reader, writer) as session:
                        await selection(session, master, counter, app)
                    require(len(owned) == 1)
                    process = owned[0]
                    if mode == "eof":
                        require(process.stdin is not None)
                        if process.stdin is not None:
                            await process.stdin.aclose()
                    else:
                        os.kill(process.pid, signal.SIGTERM)
                expected = 0 if mode == "eof" else _TERM
                await release(counter, slave, original)
                async with asyncio.timeout(_WAIT):
                    require(await owned[0].wait() == expected)
                    if mode == "prompt":
                        try:
                            await reader.receive()
                        except EndOfStream:
                            pass
                        else:
                            message = "unexpected_mcp_before_confirmation"
                            raise ValueError(message)
        wanted = b"" if mode == "eof" else b"window_picker_cancelled\n"
        require(bytes(output) == wanted)
        receipt(counter, serving=mode != "prompt", code=expected)
        require(app.poll() is None)
        require(await asyncio.to_thread(_untouched, root / "state.json"))
    finally:
        os.close(master)
        os.close(slave)


async def run(executable: Path, progress: dict[str, object]) -> None:
    with tempfile.TemporaryDirectory(prefix="cua-native-picker-") as directory:
        root = Path(directory)
        await asyncio.to_thread(root.chmod, 0o700)
        app = subprocess.Popen(  # noqa: ASYNC220,S603 # nosec B603
            [str(executable), "--state-file", str(root / "state.json")],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(90):
                progress["stage"] = "fixture"
                deadline = time.monotonic() + _WAIT
                while not (root / "state.json").exists():
                    require(app.poll() is None and time.monotonic() < deadline)
                    await asyncio.sleep(0.01)
                require(await asyncio.to_thread(_untouched, root / "state.json"))
                for number, mode in enumerate(("eof", "term", "prompt"), start=1):
                    progress["stage"] = mode
                    await case(root, app, mode)
                    progress["completed_cases"] = number
        finally:
            await _worker(lambda: _stop(app))


class Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "native_picker_invalid_arguments\n")


def main(argv: list[str] | None = None) -> None:
    parser = Parser()
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--allow-local-window-picker", action="store_true", required=True
    )
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.exit(1, "native_picker_unsupported_platform\n")
    progress: dict[str, object] = {
        "status": "failed",
        "stage": "setup",
        "completed_cases": 0,
    }
    failed = True
    try:
        asyncio.run(run(args.test_app.resolve(strict=True), progress))
        require(progress["completed_cases"] == _CASES)
        progress.update(status="passed", stage="complete")
        failed = False
    except (Exception, KeyboardInterrupt):  # noqa: BLE001 -- never expose UI metadata.
        progress["status"] = "failed"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        fd = os.open(args.report, flags, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(progress, stream)
    except OSError:
        parser.exit(1, "native_picker_report_failed\n")
    if failed:
        parser.exit(1, "native_picker_failed\n")
    sys.stdout.write("native_picker_passed\n")


if __name__ == "__main__":
    main()
