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


async def command(
    argv: list[str], cwd: Path, env: dict[str, str], seconds: int
) -> tuple[int, bytes, bytes]:
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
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
        cleanup = asyncio.create_task(stop(process))
        while not cleanup.done():
            try:
                await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                continue
        cleanup.result()


def arguments(
    codex: str, root: Path, workspace: Path, app: Path, *, model: str, effort: str
) -> list[str]:
    settings = {
        "model_provider": "openai",
        "forced_login_method": "chatgpt",
        "model_reasoning_effort": effort,
        "approval_policy": "never",
        "web_search": "disabled",
        "project_doc_max_bytes": 0,
        "agents.enabled": False,
        "mcp_servers.cua.startup_timeout_sec": 30,
        "mcp_servers.cua.tool_timeout_sec": 10,
        "mcp_servers.cua.command": sys.executable,
        "mcp_servers.cua.args": [
            "-m",
            "computer_use_agent.macos_cli",
            "--test-app",
            str(app),
            "--allow-test-window",
            "--state-file",
            str(root / "fixture.json"),
        ],
        "mcp_servers.cua.enabled_tools": ["observe", "set_checked"],
        "mcp_servers.cua.required": True,
    }
    for name in (
        "shell_tool",
        "unified_exec",
        "hooks",
        "apps",
        "plugins",
        "browser_use",
        "computer_use",
        "multi_agent",
        "multi_agent_v2",
        "code_mode",
        "code_mode_only",
        "code_mode_host",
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


def validate(out: bytes, state: Path) -> None:
    proof = evidence()
    final: object = None
    for line in out.splitlines():
        event = json.loads(line)
        proof.feed(event)
        if (
            event.get("type") == "item.completed"
            and event.get("item", {}).get("type") == "agent_message"
        ):
            final = event["item"]["text"]
    proof.finish()
    if not isinstance(final, str) or json.loads(final) != {"status": "completed"}:
        message = "invalid_final"
        raise ValueError(message)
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


async def run(app: Path, *, model: str, effort: str, root: Path) -> str:
    env = environment(dict(os.environ))
    codex = shutil.which("codex")
    if codex is None:
        return "unsupported_cli"
    code, version, _ = await command([codex, "--version"], root, env, 15)
    if code or b"codex-cli 0.171.0" not in version:
        return "unsupported_cli"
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
    code, out, error = await command(
        arguments(codex, root, workspace, app, model=model, effort=effort),
        workspace,
        env,
        DEADLINE,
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
    (root / "state.json").write_text(
        json.dumps({"status": status, "retry_allowed": False, "cleanup": "unknown"})
    )
    sys.stdout.write("codex_smoke_" + status + "\n")
    if status != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
