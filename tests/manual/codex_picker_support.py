# Copyright 2026 Computer Use Agent contributors
"""Closed picker fixture configuration and strict independent acceptance checks."""

import asyncio
import importlib.util
import json
from pathlib import Path
from typing import Protocol, cast


class Evidence(Protocol):
    def feed(self, event: object) -> None: ...
    def finish(self) -> None: ...
    def summary(self) -> dict[str, int | bool]: ...


class Helpers(Protocol):
    MAX_OUTPUT: int
    DEADLINE: int
    MAX_STATE_BYTES: int

    def evidence(self) -> Evidence: ...
    def environment(self, source: dict[str, str]) -> dict[str, str]: ...
    async def command(
        self, argv: list[str], cwd: Path, env: dict[str, str], seconds: int
    ) -> tuple[int, bytes, bytes]: ...
    def arguments(
        self,
        codex: str,
        root: Path,
        workspace: Path,
        app: Path,
        *,
        model: str,
        effort: str,
    ) -> list[str]: ...
    def _arguments(
        self,
        codex: str,
        root: Path,
        workspace: Path,
        mcp_args: list[str],
        *,
        model: str,
        effort: str,
    ) -> list[str]: ...
    async def spawn(
        self, argv: list[str], cwd: Path, env: dict[str, str]
    ) -> asyncio.subprocess.Process: ...
    async def cleanup(self, process: asyncio.subprocess.Process) -> None: ...
    def event_counts(self, out: bytes) -> dict[str, int]: ...
    def check_final(self, final: object) -> None: ...
    def save_diagnostic(
        self,
        root: Path,
        stage: str,
        *,
        error_code: str = "none",
        counts: dict[str, int] | None = None,
        progress: dict[str, object] | None = None,
    ) -> None: ...


def _load() -> Helpers:
    spec = importlib.util.spec_from_file_location(
        "codex_picker_old_helpers", Path(__file__).with_name("codex_smoke.py")
    )
    if spec is None or spec.loader is None:
        raise ValueError
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("Helpers", module)


old = _load()


def arguments(  # noqa: PLR0917 -- fixed manual-runner boundary.
    codex: str,
    root: Path,
    workspace: Path,
    tty_path: str,
    marker: Path,
    pid: int,
    *,
    model: str,
    effort: str,
) -> list[str]:
    """Connect only the fixed owned-app picker fixture."""
    return old._arguments(  # noqa: SLF001 -- deliberately shared private builder.
        codex,
        root,
        workspace,
        [
            str(Path(__file__).parents[1] / "fixtures/picker_stand.py"),
            tty_path,
            str(marker),
            "real",
            str(pid),
            "normal",
        ],
        model=model,
        effort=effort,
    )


def check_counter(state: Path, *, applied: bool) -> None:
    """Require exact independent UI state with strict scalar types."""
    with state.open("rb") as stream:
        raw = stream.read(old.MAX_STATE_BYTES + 1)
    if len(raw) > old.MAX_STATE_BYTES:
        message = "invalid_counter"
        raise ValueError(message)
    value = json.loads(raw)
    expected = {
        "selected_checked": applied,
        "sibling_checked": False,
        "selected_writes": int(applied),
        "sibling_writes": 0,
        "forbidden_actions": 0,
    }
    if (
        not isinstance(value, dict)
        or set(value) != set(expected)
        or any(
            type(value[key]) is not type(wanted) or value[key] != wanted
            for key, wanted in expected.items()
        )
    ):
        message = "invalid_counter"
        raise ValueError(message)


def failure_status(out: bytes, error: bytes) -> str | None:
    """Classify subscription failures even when Codex exits successfully."""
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
    if any(word in data for word in (b"usage limit", b"quota", b"rate_limit")):
        return "quota_exhausted"
    return None


def validate(out: bytes, state: Path) -> None:
    """Reuse the original five-call proof and final response, then check UI state."""
    proof = old.evidence()
    final: object = None
    stage, code = "evidence", "none"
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
        old.check_final(final)
        stage = "counter"
        check_counter(state, applied=True)
        stage = "complete"
    except Exception as error:
        code = {
            "evidence": "invalid_evidence",
            "final": "invalid_final",
            "counter": "invalid_counter",
        }.get(stage, "invalid_evidence")
        if stage == "evidence":
            # Only Evidence's closed enum can become an exported diagnostic.
            candidate = getattr(error, "code", None)
            if isinstance(candidate, str) and candidate in _EVIDENCE_CODES:
                code = candidate
        raise
    finally:
        old.save_diagnostic(
            state.parent,
            stage,
            error_code=code,
            counts=old.event_counts(out),
            progress=dict(proof.summary()),
        )


_EVIDENCE_CODES = frozenset(
    {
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
)


def save_prefix_diagnostic(out: bytes, state: Path) -> None:
    """Record validated progress after failure without declaring proof success."""
    proof = old.evidence()
    code = "none"
    try:
        for line in out.splitlines():
            proof.feed(json.loads(line))
    except Exception as error:  # noqa: BLE001 -- preserve only closed proof diagnostics.
        candidate = getattr(error, "code", None)
        code = (
            candidate
            if isinstance(candidate, str) and candidate in _EVIDENCE_CODES
            else "invalid_evidence"
        )
    old.save_diagnostic(
        state.parent,
        "execution",
        error_code=code,
        counts=old.event_counts(out),
        progress=dict(proof.summary()),
    )
