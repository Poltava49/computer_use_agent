# Copyright 2026 Computer Use Agent contributors
"""Explicit subscription-only Codex/MCP live acceptance runner."""

import argparse
import asyncio
import importlib.util
import json
import os
import shutil
import signal
import sys
import tempfile
from pathlib import Path
from typing import Never, Protocol, cast

MAX_OUTPUT = 1_000_000
DEADLINE = 180
MAX_STATE_BYTES = 4096


class EvidencePort(Protocol):
    def feed(self, event: object) -> None: ...
    def finish(self) -> None: ...


def evidence() -> EvidencePort:
    spec = importlib.util.spec_from_file_location(
        "codex_evidence", Path(__file__).with_name("codex_evidence.py")
    )
    if spec is None or spec.loader is None:
        message = "invalid_evidence"
        raise ValueError(message)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("EvidencePort", module.Evidence())


def environment(source: dict[str, str]) -> dict[str, str]:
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


async def capture(reader: asyncio.StreamReader) -> bytes:
    result = bytearray()
    while chunk := await reader.read(16384):
        result.extend(chunk)
        if len(result) > MAX_OUTPUT:
            message = "output_limit"
            raise ValueError(message)
    return bytes(result)


async def stop(process: asyncio.subprocess.Process) -> None:
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL):
        if process.returncode is not None:
            return
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(process.wait(), timeout=5)
        except TimeoutError:
            continue
        return
    message = "cleanup_failed"
    raise ValueError(message)


async def cleanup(process: asyncio.subprocess.Process) -> None:
    task = asyncio.create_task(stop(process))
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
    try:
        task.result()
    except Exception:
        if cancelled:
            raise asyncio.CancelledError from None
        raise
    if cancelled:
        raise asyncio.CancelledError


async def spawn(
    argv: list[str], cwd: Path, env: dict[str, str]
) -> asyncio.subprocess.Process:
    async def create() -> asyncio.subprocess.Process:
        async with asyncio.timeout(15):
            return await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                start_new_session=True,
            )

    task = asyncio.create_task(create())
    cancelled = False
    while True:
        try:
            process = await asyncio.shield(task)
            break
        except asyncio.CancelledError:
            cancelled = True
            if task.done():
                process = task.result()
                break
        except Exception:
            if cancelled:
                raise asyncio.CancelledError from None
            raise
    if cancelled:
        await cleanup(process)
        raise asyncio.CancelledError
    return process


async def command(
    argv: list[str], cwd: Path, env: dict[str, str], seconds: int
) -> tuple[int, bytes, bytes]:
    process = await spawn(argv, cwd, env)
    try:
        if process.stdout is None or process.stderr is None:
            message = "protocol_error"
            raise ValueError(message)
        async with asyncio.timeout(seconds):
            out, err = await asyncio.gather(
                capture(process.stdout), capture(process.stderr)
            )
            return await process.wait(), out, err
    finally:
        await cleanup(process)


def arguments(
    codex: str, root: Path, workspace: Path, app: Path, *, model: str, effort: str
) -> list[str]:
    return _arguments(
        codex,
        root,
        workspace,
        [
            "-m",
            "computer_use_agent.macos_cli",
            "--test-app",
            str(app),
            "--allow-test-window",
            "--state-file",
            str(root / "fixture.json"),
        ],
        model=model,
        effort=effort,
    )


def _arguments(
    codex: str,
    root: Path,
    workspace: Path,
    mcp_args: list[str],
    *,
    model: str,
    effort: str,
) -> list[str]:
    """Share fixed manual-runner configuration without expanding the public API."""
    settings = {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "model_reasoning_effort": effort,
        "approval_policy": "never",
        "web_search": "disabled",
        "project_doc_max_bytes": 0,
        "agents.enabled": False,
        "features.code_mode_host": True,
        "features.code_mode.enabled": False,
        "features.code_mode.direct_only_tool_namespaces": ["mcp__cua"],
        "mcp_servers.cua.startup_timeout_sec": 30,
        "mcp_servers.cua.tool_timeout_sec": 10,
        "mcp_servers.cua.command": sys.executable,
        "mcp_servers.cua.args": mcp_args,
        "mcp_servers.cua.enabled_tools": ["observe", "set_checked"],
        "mcp_servers.cua.required": True,
        "mcp_servers.cua.default_tools_approval_mode": "prompt",
        "mcp_servers.cua.tools.observe.approval_mode": "approve",
        "mcp_servers.cua.tools.set_checked.approval_mode": "approve",
        "mcp_servers.cua.startup_readiness": "connection",
    }
    for name in (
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
    ):
        settings["features." + name] = False
    argv = [
        codex,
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
        model,
        "--output-schema",
        str(root / "schema.json"),
    ]
    for key, value in settings.items():
        argv.extend(["-c", key + "=" + json.dumps(value)])
    argv.append(
        "Use only cua MCP. Observe false, set true with current refs, observe, "
        "set true with fresh refs, observe. Never retry failed actions. "
        'Return only {"status":"completed"} after all five calls succeed.'
    )
    return argv


_EVENT_TYPES = {
    "thread.started",
    "turn.started",
    "turn.completed",
    "turn.failed",
    "error",
    "item.started",
    "item.updated",
    "item.completed",
}
_ITEM_TYPES = {
    "mcp_tool_call",
    "agent_message",
    "reasoning",
    "todo_list",
    "command_execution",
    "file_change",
    "web_search",
    "collab_tool_call",
    "error",
}
_REASONS = {
    "confirmed",
    "already_set",
    "denied",
    "stale",
    "target_changed",
    "cancelled",
    "timeout",
    "budget",
    "rejected",
    "mismatch",
    "busy",
    "unsupported",
    "pending_review",
    "invalid_arguments",
    "internal_error",
}
_ERROR_CODES = {
    "unexpected_event",
    "unexpected_item",
    "unexpected_tool",
    "unexpected_server",
    "tool_failed",
    "invalid_observe",
    "wrong_action",
    "wrong_result",
    "pending_calls",
    "missing_terminal",
    "premature_terminal",
    "late_event",
    "lifecycle_error",
    "extra_call",
    "invalid_evidence",
}


def label(value: object, allowed: set[str]) -> str:
    return value if isinstance(value, str) and value in allowed else "unexpected"


def error_label(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("message")
    if not isinstance(value, str):
        return "unexpected"
    if value.startswith("Code Mode is unavailable because "):
        return "code_mode_unavailable"
    lowered = value.lower()
    markers = {
        "transport_closed": (
            "transport closed",
            "transport_closed",
            "transport has been closed",
        ),
        "connection_closed": (
            "connection closed",
            "connection_closed",
            "connection reset",
            "broken pipe",
        ),
        "timeout": ("timed out", "timeout", "deadline exceeded"),
        "unknown_tool": ("unknown tool", "unknown_tool", "tool not found"),
        "invalid_arguments": (
            "invalid arguments",
            "invalid_arguments",
            "invalid params",
            "invalid_params",
        ),
        "approval_denied": (
            "approval denied",
            "approval_denied",
            "approval required",
            "requires approval",
        ),
        "permission_denied": (
            "permission denied",
            "permission_denied",
            "not permitted",
        ),
        "unsupported": ("unsupported", "not supported"),
        "denied": ("denied",),
    }
    for code, words in markers.items():
        if any(word in lowered for word in words):
            return code
    return "unexpected"


def event_counts(out: bytes) -> dict[str, int]:
    counts: dict[str, int] = {}
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            key = "invalid_json"
        else:
            event = event if isinstance(event, dict) else {}
            parts = [label(event.get("type"), _EVENT_TYPES)]
            if event.get("error") is not None:
                parts.append(error_label(event["error"]))
            item = event.get("item")
            if isinstance(item, dict):
                parts.append(label(item.get("type"), _ITEM_TYPES))
                if item.get("type") == "error":
                    parts.append(error_label(item.get("message")))
                if item.get("error") is not None:
                    parts.append(error_label(item["error"]))
                if item.get("type") == "mcp_tool_call":
                    parts.append(label(item.get("tool"), {"observe", "set_checked"}))
                    parts.append(
                        label(
                            item.get("status"), {"in_progress", "completed", "failed"}
                        )
                    )
                    result = item.get("result")
                    result = result if isinstance(result, dict) else {}
                    value = result.get("structured_content")
                    value = value if isinstance(value, dict) else {}
                    parts.append(label(value.get("reason"), _REASONS))
            key = ":".join(parts)
        counts[key] = counts.get(key, 0) + 1
    return counts


def save_diagnostic(
    root: Path,
    stage: str,
    *,
    error_code: str = "none",
    counts: dict[str, int] | None = None,
    progress: dict[str, object] | None = None,
) -> None:
    safe: dict[str, object] = {
        "stage": stage,
        "error_code": error_code,
        "counts": counts or {},
    }
    for name in ("accepted_steps", "pending_calls"):
        value = (progress or {}).get(name, 0)
        safe[name] = value if type(value) is int else 0
    (root / "diagnostics.json").write_text(json.dumps(safe))


def check_final(final: object) -> None:
    if not isinstance(final, str) or json.loads(final) != {"status": "completed"}:
        message = "invalid_final"
        raise ValueError(message)


def check_counter(state: Path) -> None:
    with state.open("rb") as stream:
        raw = stream.read(MAX_STATE_BYTES + 1)
    if len(raw) > MAX_STATE_BYTES:
        message = "invalid_counter"
        raise ValueError(message)
    counter = json.loads(raw)
    if (
        not isinstance(counter, dict)
        or set(counter) != {"checked", "writes"}
        or counter["checked"] is not True
        or type(counter["writes"]) is not int
        or counter["writes"] != 1
    ):
        message = "invalid_counter"
        raise ValueError(message)


def validate(out: bytes, state: Path) -> None:
    proof = evidence()
    final: object = None
    stage = "evidence"
    code = "none"
    counts = event_counts(out)
    try:
        for line in out.splitlines():
            event = json.loads(line)
            proof.feed(event)
            if (
                event.get("type") == "item.completed"
                and event.get("item", {}).get("type") == "agent_message"
            ):
                final = event["item"]["text"]
        proof.finish()
        stage = "final"
        check_final(final)
        stage = "counter"
        check_counter(state)
        stage = "complete"
    except Exception as error:
        code = {
            "evidence": "invalid_evidence",
            "final": "invalid_final",
            "counter": "invalid_counter",
        }.get(stage, "invalid_evidence")
        if stage == "evidence":
            candidate = getattr(error, "code", None)
            if isinstance(candidate, str) and candidate in _ERROR_CODES:
                code = candidate
        raise
    finally:
        progress: object = getattr(proof, "summary", dict)()
        save_diagnostic(
            state.parent,
            stage,
            error_code=code,
            counts=counts,
            progress=progress if isinstance(progress, dict) else {},
        )


async def run(app: Path, *, model: str, effort: str, root: Path) -> str:
    save_diagnostic(root, "capabilities")
    env = environment(dict(os.environ))
    codex = shutil.which("codex")
    if codex is None:
        return "unsupported_cli"
    code, version, _ = await command([codex, "--version"], root, env, 15)
    if code or b"codex-cli 0.171.0" not in version:
        return "unsupported_cli"
    save_diagnostic(root, "authentication")
    code, login, error = await command([codex, "login", "status"], root, env, 15)
    if code or b"Logged in using ChatGPT" not in login + error:
        return "auth_required"
    workspace = root / "workspace"
    workspace.mkdir(mode=0o700)
    (root / "schema.json").write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {"status": {"type": "string", "enum": ["completed"]}},
                "required": ["status"],
                "additionalProperties": False,
            }
        )
    )
    save_diagnostic(root, "execution")
    code, out, error = await command(
        arguments(codex, root, workspace, app, model=model, effort=effort),
        workspace,
        env,
        DEADLINE,
    )
    save_diagnostic(
        root,
        "execution",
        error_code="execution_failed" if code else "none",
        counts=event_counts(out),
    )
    if code:
        data = (out + error).lower()
        if any(
            word in data
            for word in (
                b"unauthorized",
                b"not logged in",
                b"login expired",
                b"token expired",
                b"token_expired",
                b"authentication failed",
            )
        ):
            return "auth_required"
        return (
            "quota_exhausted"
            if any(word in data for word in (b"usage limit", b"quota", b"rate_limit"))
            else "execution_failed"
        )
    await asyncio.to_thread(validate, out, root / "fixture.json")
    return "passed"


async def bounded_run(app: Path, *, model: str, effort: str, root: Path) -> str:
    async with asyncio.timeout(DEADLINE):
        return await run(app, model=model, effort=effort, root=root)


class Parser(argparse.ArgumentParser):
    def error(self, _message: str) -> Never:
        self.exit(2, "invalid_arguments\n")


def execute(args: argparse.Namespace) -> str:
    root = Path(tempfile.mkdtemp(prefix="cua-codex-"))
    status = "execution_failed"
    try:
        status = asyncio.run(
            bounded_run(
                args.test_app.resolve(strict=True),
                model=args.model,
                effort=args.reasoning,
                root=root,
            )
        )
    except TimeoutError:
        status = "timeout"
    except (KeyboardInterrupt, asyncio.CancelledError):
        status = "cancelled"
    except Exception:  # noqa: BLE001 -- never expose raw model events or private paths.
        status = "invalid_evidence"
    diagnostic_path = root / "diagnostics.json"
    details = (
        json.loads(diagnostic_path.read_text())
        if diagnostic_path.is_file()
        else {"stage": "startup", "counts": {}, "accepted_steps": 0, "pending_calls": 0}
    )
    if status != "passed" and details.get("error_code") in {
        None,
        "none",
        "execution_failed",
    }:
        details["error_code"] = status
    (root / "state.json").write_text(
        json.dumps(
            {"status": status, "retry_allowed": False, "cleanup": "unknown", **details}
        )
    )
    return status


def main(argv: list[str] | None = None) -> None:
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
        status = execute(args)
    except Exception:  # noqa: BLE001 -- persistence failures must not expose private paths.
        parser.exit(1, "codex_smoke_state_error\n")
    sys.stdout.write("codex_smoke_" + status + "\n")
    if status != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
