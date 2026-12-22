# Copyright 2026 Computer Use Agent contributors
"""Explicit Codex subscription smoke with an isolated local picker operator."""

import argparse
import asyncio
import importlib.util
import json
import os
import select
import shutil
import sys
import tempfile
import termios
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from types import ModuleType
from typing import Never
from uuid import RFC_4122, UUID


def load_support() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "codex_picker_support", Path(__file__).with_name("codex_picker_support.py")
    )
    if spec is None or spec.loader is None:
        raise ValueError
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_CANDIDATES = 2
_UUID_VERSION = 4
_MAX_TTY = 4096


def invalid() -> Never:
    message = "confirmation_failed"
    raise ValueError(message)


def catalog_prompt(raw: bytes) -> bytes:
    suffix = b"\nReply PICK N\n> "
    if not raw.endswith(suffix):
        invalid()
    value = json.loads(raw[: -len(suffix)])
    if type(value) is not list or len(value) != _CANDIDATES:
        invalid()
    for index, item in enumerate(value):
        if type(item) is not dict or set(item) != {"index", "role", "enabled"}:
            invalid()
        if (
            type(item["index"]) is not int
            or item["index"] != index
            or item["role"] != "checkbox"
            or item["enabled"] is not True
        ):
            invalid()
    return b"PICK 0\n"


def preview_prompt(raw: bytes) -> bytes:
    try:
        line, rest = raw.split(b"\n", 1)
        value = json.loads(line)
        if type(value) is not dict or set(value) != {
            "role",
            "checked",
            "writable",
            "challenge",
        }:
            invalid()
        nonce = value["challenge"]
        parsed = UUID(nonce)
        if (
            type(nonce) is not str
            or str(parsed) != nonce
            or parsed.version != _UUID_VERSION
            or parsed.variant != RFC_4122
            or value["role"] != "checkbox"
            or value["checked"] is not False
            or value["writable"] is not True
        ):
            invalid()
        answer = "CONFIRM " + nonce
        if rest != ("Reply " + answer + "\n> ").encode():
            invalid()
        return (answer + "\n").encode()
    except (ValueError, TypeError, AttributeError):
        invalid()


def driver(master: int, stop: Event) -> None:
    for seconds, parser in ((30, catalog_prompt), (5, preview_prompt)):
        deadline = time.monotonic() + seconds
        raw = bytearray()
        while not raw.endswith(b"\n> "):
            if stop.is_set():
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                invalid()
            if not select.select([master], [], [], min(0.05, remaining))[0]:
                continue
            part = os.read(master, _MAX_TTY + 1 - len(raw))
            if not part:
                invalid()
            raw.extend(part)
            if len(raw) > _MAX_TTY:
                invalid()
        reply = parser(bytes(raw))
        if stop.is_set():
            return
        if os.write(master, reply) != len(reply):
            invalid()


async def drain(task: asyncio.Task[object]) -> None:
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
        except Exception:  # noqa: BLE001 -- retrieve the retained task failure below.
            break
    try:
        task.result()
    finally:
        if cancelled:
            raise asyncio.CancelledError


def terminal_settings(fd: int) -> list[object]:
    result = termios.tcgetattr(fd)
    if sys.platform == "darwin":
        result[3] &= ~termios.PENDIN
    return list(result)


@dataclass
class Runtime:
    root: Path
    support: ModuleType
    stage: str = "capabilities"
    status: str = "execution_failed"
    primary_status: str = "execution_failed"
    master: int = -1
    slave: int = -1
    child: asyncio.subprocess.Process | None = None
    operator: asyncio.Task[object] | None = None
    original: list[object] | None = None
    stop: Event = field(default_factory=Event)
    out: bytes = b""
    err: bytes = b""
    model_cleanup_failed: bool = False

    async def preflight(self, env: dict[str, str]) -> str | None:
        codex = shutil.which("codex")
        if codex is None:
            self.status = "unsupported_cli"
            return None
        code, out, _err = await self.support.old.command(
            [codex, "--version"], self.root, env, 15
        )
        if code or b"codex-cli 0.171.0" not in out:
            self.status = "unsupported_cli"
            return None
        self.stage = "authentication"
        code, out, err = await self.support.old.command(
            [codex, "login", "status"], self.root, env, 15
        )
        if code or b"Logged in using ChatGPT" not in out + err:
            self.status = "auth_required"
            return None
        return str(codex)

    async def fixture(self, app: Path, env: dict[str, str]) -> Path:
        self.stage = "fixture"
        self.child = await self.support.old.spawn(
            [str(app), "--state-file", str(self.root / "fixture.json")], self.root, env
        )
        async with asyncio.timeout(15):
            while not (self.root / "fixture.json").is_file():
                if self.child.returncode is not None:
                    invalid()
                await asyncio.sleep(0.01)
        self.support.check_counter(self.root / "fixture.json", applied=False)
        workspace = self.root / "workspace"
        workspace.mkdir(mode=0o700)
        (self.root / "schema.json").write_text(
            json.dumps(
                {
                    "type": "object",
                    "properties": {"status": {"type": "string", "enum": ["completed"]}},
                    "required": ["status"],
                    "additionalProperties": False,
                }
            )
        )
        self.master, self.slave = os.openpty()
        # Private PTY output is byte-exact; preserve this baseline for restoration.
        settings = termios.tcgetattr(self.slave)
        settings[1] &= ~termios.ONLCR
        termios.tcsetattr(self.slave, termios.TCSANOW, settings)
        self.original = terminal_settings(self.slave)
        self.operator = asyncio.create_task(
            asyncio.to_thread(driver, self.master, self.stop)
        )
        return workspace

    async def collect(self, reader: asyncio.StreamReader, *, stderr: bool) -> None:
        while chunk := await reader.read(16384):
            previous = self.err if stderr else self.out
            if len(previous) + len(chunk) > self.support.old.MAX_OUTPUT:
                invalid()
            if stderr:
                self.err += chunk
            else:
                self.out += chunk

    async def finish_model(
        self,
        process: asyncio.subprocess.Process,
        readers: list[asyncio.Task[None]],
    ) -> None:
        try:
            await self.support.old.cleanup(process)
        except Exception:  # noqa: BLE001 -- retain safe cleanup status only.
            self.model_cleanup_failed = True
        finally:
            if readers:
                _done, pending = await asyncio.wait(readers, timeout=2)
                for task in pending:
                    task.cancel()
                await asyncio.gather(*readers, return_exceptions=True)

    async def model_command(
        self,
        argv: list[str],
        workspace: Path,
        env: dict[str, str],
    ) -> int:
        process = await self.support.old.spawn(argv, workspace, env)
        readers: list[asyncio.Task[None]] = []
        group: asyncio.Future[list[None]] | None = None
        try:
            if process.stdout is None or process.stderr is None:
                invalid()
            readers = [
                asyncio.create_task(self.collect(process.stdout, stderr=False)),
                asyncio.create_task(self.collect(process.stderr, stderr=True)),
            ]
            group = asyncio.gather(*readers)
            await asyncio.shield(group)
            return int(await process.wait())
        finally:
            cleanup = asyncio.create_task(self.finish_model(process, readers))
            try:
                await drain(cleanup)
            finally:
                if group is not None and group.done() and not group.cancelled():
                    group.exception()
                self.support.save_prefix_diagnostic(
                    self.out, self.root / "fixture.json"
                )

    async def execute(self, app: Path, model: str, effort: str) -> None:
        env = self.support.old.environment(dict(os.environ))
        codex = await self.preflight(env)
        if codex is None:
            return
        workspace = await self.fixture(app, env)
        assert self.child is not None
        self.stage = "execution"
        code = await self.model_command(
            self.support.arguments(
                codex,
                self.root,
                workspace,
                os.ttyname(self.slave),
                self.root / "picker.marker",
                self.child.pid,
                model=model,
                effort=effort,
            ),
            workspace,
            env,
        )
        failure = self.support.failure_status(self.out, self.err)
        if failure is not None:
            self.status = str(failure)
        elif code:
            self.status = "execution_failed"
        else:
            await self.verify()

    async def verify(self) -> None:
        self.stage = "confirmation"
        assert self.operator is not None
        await drain(self.operator)
        if not all(
            (self.root / name).is_file() for name in ("picker.served", "picker.closed")
        ):
            invalid()
        if self.child is None or self.child.returncode is not None:
            invalid()
        self.stage = "validation"
        self.support.validate(self.out, self.root / "fixture.json")
        self.status = "passed"

    async def finish(self) -> tuple[str, bool]:
        failed = self.model_cleanup_failed
        cancelled = False
        self.stop.set()
        if self.operator is not None:
            try:
                await drain(self.operator)
            except asyncio.CancelledError:
                cancelled = True
            except Exception:  # noqa: BLE001 -- retained worker failure is sanitized.
                if self.status == "passed":
                    failed = True
        failed |= self.close_terminal()
        if self.child is not None:
            try:
                await self.support.old.cleanup(self.child)
            except asyncio.CancelledError:
                cancelled = True
            except Exception:  # noqa: BLE001 -- every independent resource is attempted.
                failed = True
        failed |= (self.root / "picker.served").exists() and not (
            self.root / "picker.closed"
        ).is_file()
        return ("failed" if failed else "complete"), cancelled

    def close_terminal(self) -> bool:
        failed = False
        if self.original is not None:
            try:
                failed = terminal_settings(self.slave) != self.original
            except (OSError, termios.error):
                failed = True
        for fd in (self.master, self.slave):
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    failed = True
        return failed

    def validation_status(self) -> str:
        path = self.root / "diagnostics.json"
        if path.is_file():
            value = json.loads(path.read_text())
            if value.get("error_code") == "invalid_counter":
                return "invalid_counter"
        return "invalid_evidence"

    def persist(self, cleanup: str) -> None:
        path = self.root / "diagnostics.json"
        if not path.is_file():
            self.support.old.save_diagnostic(
                self.root, self.stage, counts=self.support.old.event_counts(self.out)
            )
        details = json.loads(path.read_text())
        if details.get("error_code") == "none" and self.status != "passed":
            details["error_code"] = self.status
        (self.root / "state.json").write_text(
            json.dumps(
                {
                    **details,
                    "runner_stage": self.stage,
                    "status": self.status,
                    "primary_status": self.primary_status,
                    "retry_allowed": False,
                    "cleanup": cleanup,
                }
            )
        )


async def run(app: Path, *, model: str, effort: str, root: Path) -> str:
    runtime = Runtime(root, load_support())
    try:
        async with asyncio.timeout(180):
            await runtime.execute(app, model, effort)
    except (KeyboardInterrupt, asyncio.CancelledError):
        runtime.status = "cancelled"
    except TimeoutError:
        runtime.status = "timeout"
    except Exception:  # noqa: BLE001 -- no raw exception reaches State.
        runtime.status = {
            "confirmation": "confirmation_failed",
            "validation": "invalid_evidence",
            "fixture": "invalid_counter",
        }.get(runtime.stage, "execution_failed")
        if runtime.stage == "validation":
            runtime.status = runtime.validation_status()
    finally:
        cleanup, cancelled = await runtime.finish()
        if cancelled:
            runtime.status = "cancelled"
        runtime.primary_status = runtime.status
        if cleanup == "failed":
            runtime.status = "cleanup_failed"
        runtime.persist(cleanup)
    return runtime.status


class Parser(argparse.ArgumentParser):
    """Keep local argument diagnostics constant."""

    def error(self, _message: str) -> Never:
        self.exit(2, "invalid_arguments\n")


def main(argv: list[str] | None = None) -> None:
    """Require explicit live authorization before creating runtime resources."""
    parser = Parser()
    parser.add_argument("--test-app", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument(
        "--reasoning",
        choices=["minimal", "low", "medium", "high", "xhigh"],
        required=True,
    )
    parser.add_argument("--allow-test-window", action="store_true", required=True)
    args = parser.parse_args(argv)
    if sys.platform != "darwin":
        parser.exit(1, "unsupported_platform\n")
    try:
        root = Path(tempfile.mkdtemp(prefix="cua-codex-picker-"))
        status = asyncio.run(
            run(
                args.test_app.resolve(strict=True),
                model=args.model,
                effort=args.reasoning,
                root=root,
            )
        )
    except Exception:  # noqa: BLE001 -- persistence failures have a constant diagnostic.
        parser.exit(1, "codex_picker_smoke_state_error\n")
    sys.stdout.write("codex_picker_smoke_" + status + "\n")
    if status != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
