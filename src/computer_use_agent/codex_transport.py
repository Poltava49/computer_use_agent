# Copyright 2026 Computer Use Agent contributors
"""Subscription-only Codex transport; authority stays in the Swift core."""

import json
import math
import os
import selectors
import signal

# Fixed trusted executable and argv; shell is never enabled.
import subprocess  # nosec B404
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, cast

from computer_use_agent.codex_events import MAX_OUTPUT, CodexEventDecoder, strict_json

MAX_PROMPT = 131072
MAX_TIMEOUT_MS = 10000
MAX_FRAME = 262144
MODEL = "gpt-6.1-terra"
ProcessFactory = Callable[..., subprocess.Popen[bytes]]


@dataclass(frozen=True)
class CodexRequest:
    """Immutable serialized schema and explicitly permitted prompt."""

    prompt: str
    schema_json: bytes
    timeout_ms: int

    def __post_init__(self) -> None:
        """Validate direct construction as strictly as a wire request."""
        if (
            type(self.prompt) is not str
            or not self.prompt
            or "\0" in self.prompt
            or len(self.prompt.encode("utf-8")) > MAX_PROMPT
            or type(self.timeout_ms) is not int
            or not 1 <= self.timeout_ms <= MAX_TIMEOUT_MS
            or type(self.schema_json) is not bytes
        ):
            message = "Invalid request"
            raise ValueError(message)
        schema = strict_json(self.schema_json)
        if not isinstance(schema, dict) or schema.get("type") != "object":
            message = "Invalid request"
            raise ValueError(message)
        frame = {
            "schema_version": 1,
            "prompt": self.prompt,
            "schema": schema,
            "timeout_ms": self.timeout_ms,
        }
        if len(json.dumps(frame, ensure_ascii=False).encode()) > MAX_FRAME:
            message = "Invalid request"
            raise ValueError(message)

    @classmethod
    def from_dict(cls, value: object) -> "CodexRequest":
        """Reject coercion, extra fields and non-object schemas."""
        if not isinstance(value, dict) or set(value) != {
            "schema_version",
            "prompt",
            "schema",
            "timeout_ms",
        }:
            message = "Invalid request"
            raise ValueError(message)
        if (
            type(value["schema_version"]) is not int
            or value["schema_version"] != 1
            or not isinstance(value["prompt"], str)
            or type(value["timeout_ms"]) is not int
        ):
            message = "Invalid request"
            raise ValueError(message)
        schema = json.dumps(value["schema"], allow_nan=False).encode()
        return cls(value["prompt"], schema, value["timeout_ms"])


def environment(source: Mapping[str, str]) -> dict[str, str]:
    """Pass native authentication locations without exporting credentials."""
    allowed = {
        "PATH",
        "HOME",
        "CODEX_HOME",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "USER",
        "LOGNAME",
        "SHELL",
        "XDG_CONFIG_HOME",
    }
    return {key: value for key, value in source.items() if key in allowed}


def build_argv(codex: Path, workspace: Path, schema_path: Path) -> list[str]:
    """Build a fixed provider command with no user content in its arguments."""
    settings: dict[str, object] = {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "model_reasoning_effort": "medium",
        "approval_policy": "never",
        "web_search": "disabled",
        "project_doc_max_bytes": 0,
        "agents.enabled": False,
        "features.code_mode_host": False,
        "features.code_mode.enabled": False,
        "features.shell_snapshot": False,
        "features.skip_host_skill_discovery": True,
        "tools.update_plan.enabled": False,
        "tools.experimental_request_user_input.enabled": False,
    }
    for key in (
        "shell_tool",
        "unified_exec",
        "hooks",
        "apps",
        "plugins",
        "browser_use",
        "computer_use",
        "multi_agent_v2",
        "code_mode_only",
        "code_mode_host_grpc",
        "in_app_browser",
        "in_app_local_automation",
        "image_generation",
        "view_image",
        "skill_search",
        "skill_mcp_dependency_install",
        "workspace_dependencies",
        "sleep_tool",
        "tool_suggest",
        "goals",
    ):
        settings["features." + key] = False
    argv = [
        str(codex),
        "exec",
        "--strict-config",
        "--ignore-user-config",
        "--ephemeral",
        "--json",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--cd",
        str(workspace),
        "--model",
        MODEL,
        "--output-schema",
        str(schema_path),
        "-",
    ]
    for key, value in settings.items():
        argv.extend(["-c", key + "=" + json.dumps(value)])
    return argv


def _cleanup(
    process: subprocess.Popen[bytes], signal_group: Callable[[int, int], None]
) -> bool:
    """Reap last: the unreaped child reserves its PID and group identity."""
    failed = False
    if process.returncode is None:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                signal_group(process.pid, sig)
            except ProcessLookupError:
                pass
            except OSError:
                failed = True
            if sig == signal.SIGTERM:
                # Do not poll/reap during the grace period: descendants may hold pipes.
                threading.Event().wait(1)
    try:
        process.wait(timeout=1)
    except (subprocess.TimeoutExpired, OSError):
        failed = True
    return failed


def _streams(process: subprocess.Popen[bytes]) -> tuple[IO[bytes], ...]:
    if process.stdin is None or process.stdout is None or process.stderr is None:
        message = "Missing pipe"
        raise OSError(message)
    return process.stdin, process.stdout, process.stderr


@dataclass
class _Transfer:
    decoder: CodexEventDecoder
    payload: bytes
    stdin: IO[bytes]
    position: int = 0
    count: int = 0

    def ready(
        self, key: selectors.SelectorKey, selector: selectors.BaseSelector
    ) -> None:
        if key.data == "in":
            self.position += os.write(
                key.fd, self.payload[self.position : self.position + 4096]
            )
            if self.position == len(self.payload):
                selector.unregister(key.fileobj)
                self.stdin.close()
            return
        chunk = os.read(key.fd, 4096)
        self.count += len(chunk)
        if not chunk:
            selector.unregister(key.fileobj)
        elif self.count > MAX_OUTPUT:
            self.decoder.abort("output_limit")
        elif key.data == "out":
            self.decoder.feed(chunk)


def _pump(
    process: subprocess.Popen[bytes],
    request: CodexRequest,
    decoder: CodexEventDecoder,
    *,
    deadline: float,
    cancel: Callable[[], bool],
    clock: Callable[[], float],
) -> None:
    streams = _streams(process)
    payload = request.prompt.encode("utf-8")
    transfer = _Transfer(decoder, payload, streams[0])
    previous = clock()
    with selectors.DefaultSelector() as selector:
        for stream, name, event in zip(
            streams,
            ("in", "out", "err"),
            (selectors.EVENT_WRITE, selectors.EVENT_READ, selectors.EVENT_READ),
            strict=True,
        ):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, event, name)
        while selector.get_map() and not decoder.failed:
            now = clock()
            if not math.isfinite(now) or now < previous:
                decoder.abort("invalid_input")
                break
            previous = now
            stopped = cancel()
            if stopped or now >= deadline:
                decoder.abort("cancelled" if stopped else "deadline")
                break
            for key, _ in selector.select(min(0.05, deadline - now)):
                try:
                    transfer.ready(key, selector)
                except BlockingIOError:
                    continue
        if not decoder.failed:
            _wait_process(process, decoder, deadline, cancel, clock)


def _wait_process(
    process: subprocess.Popen[bytes],
    decoder: CodexEventDecoder,
    deadline: float,
    cancel: Callable[[], bool],
    clock: Callable[[], float],
) -> None:
    remaining = deadline - clock()
    stopped = cancel()
    if stopped or remaining <= 0:
        decoder.abort("cancelled" if stopped else "deadline")
        return
    try:
        process.wait(timeout=remaining)
    except subprocess.TimeoutExpired:
        decoder.abort("deadline")


def _close(process: subprocess.Popen[bytes]) -> bool:
    failed = False
    for stream in (process.stdin, process.stdout, process.stderr):
        if stream is not None:
            try:
                stream.close()
            except OSError:
                failed = True
    return failed


def _operation(
    request: CodexRequest,
    codex: Path,
    root: Path,
    *,
    decoder: CodexEventDecoder,
    deadline: float,
    cancel: Callable[[], bool],
    clock: Callable[[], float],
    process_factory: ProcessFactory,
    signal_group: Callable[[int, int], None],
) -> tuple[int, bool]:
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    schema = root / "schema.json"
    with schema.open("xb") as handle:
        schema.chmod(0o600)
        handle.write(request.schema_json)
    stopped = cancel()
    if stopped or clock() >= deadline:
        decoder.abort("cancelled" if stopped else "deadline")
        return 1, False
    try:
        process = process_factory(
            build_argv(codex, workspace, schema),
            cwd=workspace,
            env=environment(os.environ),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
    except OSError:
        decoder.abort("spawn_failed")
        return 1, False
    cleanup_failed = False
    try:
        _pump(process, request, decoder, deadline=deadline, cancel=cancel, clock=clock)
    except (OSError, ValueError):
        decoder.abort("io_failed")
    finally:
        if process.returncode is None:
            cleanup_failed = _cleanup(process, signal_group)
        cleanup_failed = _close(process) or cleanup_failed
    code = process.returncode if process.returncode is not None else 1
    return code, cleanup_failed


def run_codex(
    request: CodexRequest,
    *,
    codex: Path,
    cancel: Callable[[], bool] = lambda: False,
    clock: Callable[[], float] = time.monotonic,
    process_factory: ProcessFactory = subprocess.Popen,
    signal_group: Callable[[int, int], None] = os.killpg,
) -> dict[str, object]:
    """Run once with bounded IO and cleanup of its own process group."""
    decoder = CodexEventDecoder()
    started = clock()
    if cancel():
        decoder.abort("cancelled")
        return decoder.finish(1)
    if not math.isfinite(started):
        decoder.abort("invalid_input")
        return decoder.finish(1)
    deadline = started + request.timeout_ms / 1000
    code, cleanup_failed = 1, False
    try:
        if (
            not codex.is_absolute()
            or not codex.is_file()
            or not os.access(codex, os.X_OK)
        ):
            decoder.abort("invalid_input")
        else:
            with tempfile.TemporaryDirectory(prefix="cua-codex-") as name:
                code, cleanup_failed = _operation(
                    request,
                    codex,
                    Path(name),
                    decoder=decoder,
                    deadline=deadline,
                    cancel=cancel,
                    clock=clock,
                    process_factory=process_factory,
                    signal_group=signal_group,
                )
    except (OSError, ValueError):
        decoder.abort("io_failed")
    if cleanup_failed:
        decoder.abort("cleanup_failed")
    if cancel():
        decoder.abort("cancelled")
    elif clock() >= deadline:
        decoder.abort("deadline")
    reply = decoder.finish(code)
    cast("dict[str, object]", reply["diagnostics"])["cleanup_failed"] = cleanup_failed
    return reply
