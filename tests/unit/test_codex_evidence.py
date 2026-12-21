# Copyright 2026 Computer Use Agent contributors

import runpy
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

if TYPE_CHECKING:
    from collections.abc import Callable
from uuid import uuid4

import pytest

_SCRIPT = Path(__file__).parents[1] / "manual" / "codex_evidence.py"
_A = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
_B = "1fa4120e-191e-48f4-a7b6-cd5f30bad122"


def event(
    tool: str, arguments: object, result: object, index: int
) -> dict[str, object]:
    return {
        "type": "item.completed",
        "item": {
            "type": "mcp_tool_call",
            "id": str(index),
            "server": "cua",
            "tool": tool,
            "arguments": arguments,
            "status": "completed",
            "error": None,
            "result": {"structured_content": result, "content": []},
        },
    }


def sequence() -> list[dict[str, object]]:
    observed = {
        "snapshot_id": _A,
        "element_id": _B,
        "role": "checkbox",
        "checked": False,
    }
    fresh = {
        **observed,
        "snapshot_id": str(uuid4()),
        "element_id": str(uuid4()),
        "checked": True,
    }
    args = {"snapshot_id": _A, "element_id": _B, "desired": True}
    confirmed = {
        "status": "completed",
        "verified": True,
        "effect": "applied",
        "reason": "confirmed",
    }
    return [
        event("observe", {}, observed, 0),
        event("set_checked", args, confirmed, 1),
        event("observe", {}, fresh, 2),
        event(
            "set_checked",
            {
                **args,
                "snapshot_id": fresh["snapshot_id"],
                "element_id": fresh["element_id"],
            },
            {**confirmed, "effect": "not_sent", "reason": "already_set"},
            3,
        ),
        event(
            "observe",
            {},
            {
                **observed,
                "snapshot_id": str(uuid4()),
                "element_id": str(uuid4()),
                "checked": True,
            },
            4,
        ),
        {"type": "turn.completed", "usage": {}},
    ]


class Proof(Protocol):
    def feed(self, event: object) -> None: ...
    def finish(self) -> None: ...


def evidence() -> Proof:
    return cast("Callable[[], Proof]", runpy.run_path(str(_SCRIPT))["Evidence"])()


def consume(proof: Proof, items: list[dict[str, object]]) -> None:
    for value in items:
        proof.feed(value)
    proof.finish()


def test_complete_evidence() -> None:
    proof = evidence()
    proof.feed({"type": "thread.started", "thread_id": "unused"})
    for item in sequence():
        proof.feed(item)
    proof.finish()


@pytest.mark.parametrize(
    "mutation",
    ["foreign", "wrong_refs", "bool_int", "extra", "duplicate", "tool", "error"],
)
def test_reject_invalid_evidence(mutation: str) -> None:
    proof = evidence()
    items = sequence()
    item = cast("dict[str, Any]", items[1]["item"])
    if mutation == "foreign":
        item["server"] = "foreign"
    elif mutation == "wrong_refs":
        item["arguments"]["snapshot_id"] = _B
    elif mutation == "bool_int":
        item["arguments"]["desired"] = 1
    elif mutation == "extra":
        item["arguments"]["extra"] = True
    elif mutation == "duplicate":
        item["id"] = "0"
    elif mutation == "tool":
        item["type"] = "command_execution"
    else:
        item["error"] = {"message": "SECRET"}
    with pytest.raises(ValueError, match="invalid_evidence"):
        consume(proof, items)


def test_incomplete_or_extra_evidence() -> None:
    proof = evidence()
    with pytest.raises(ValueError, match="invalid_evidence"):
        proof.finish()
    for item in sequence():
        proof.feed(item)
    with pytest.raises(ValueError, match="invalid_evidence"):
        proof.feed(sequence()[0])


@pytest.mark.parametrize(
    "mutation",
    [
        "pending",
        "missing_terminal",
        "duplicate_terminal",
        "late_item",
        "contradictory",
        "restart",
    ],
)
def test_reject_incomplete_lifecycle(mutation: str) -> None:
    items = sequence()
    pending = event("observe", {}, None, 10)
    pending["type"] = "item.started"
    cast("dict[str, object]", pending["item"])["status"] = "in_progress"
    if mutation == "pending":
        items.insert(-1, pending)
    elif mutation == "missing_terminal":
        items.pop()
    elif mutation == "duplicate_terminal":
        items.append({"type": "turn.completed"})
    elif mutation == "late_item":
        items.append({"type": "item.completed", "item": {"type": "agent_message"}})
    elif mutation == "restart":
        restarted = {**items[0], "type": "item.started"}
        items.insert(1, restarted)
    else:
        started = {
            **items[0],
            "type": "item.started",
            "item": {
                **cast("dict[str, object]", items[0]["item"]),
                "arguments": {"extra": True},
                "status": "in_progress",
            },
        }
        items.insert(0, started)
    with pytest.raises(ValueError, match="invalid_evidence"):
        consume(evidence(), items)


def test_started_updated_completed() -> None:
    proof = evidence()
    for completed in sequence():
        if completed["type"] == "item.completed":
            item = cast("dict[str, object]", completed["item"])
            pending = {**item, "status": "in_progress", "result": None}
            proof.feed({"type": "item.started", "item": pending})
            proof.feed({"type": "item.updated", "item": pending})
        proof.feed(completed)
    proof.finish()


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ("server", "unexpected_server"),
        ("item", "unexpected_item"),
        ("error", "tool_failed"),
        ("observe", "invalid_observe"),
    ],
)
def test_safe_failure_diagnostics(mutation: str, code: str) -> None:
    proof = evidence()
    value = sequence()[0]
    item = cast("dict[str, Any]", value["item"])
    if mutation == "server":
        item["server"] = "SECRET"
    elif mutation == "item":
        item["type"] = "SECRET"
    elif mutation == "error":
        item["error"] = {"message": "SECRET"}
    else:
        item["result"]["structured_content"]["checked"] = "SECRET"
    with pytest.raises(ValueError, match="invalid_evidence") as failed:
        proof.feed(value)
    error = cast("Any", failed.value)
    assert str(error) == "invalid_evidence:" + code
    assert error.code == code
    assert error.accepted_steps == 0
    assert error.pending_calls == 0
    summary = cast("Any", proof).summary()
    assert summary == {"accepted_steps": 0, "pending_calls": 0, "terminal": False}
    assert "SECRET" not in str(summary) + str(error)
    assert cast("Any", proof).accepted_calls == 0


@pytest.mark.parametrize("kind", ["item.started", "item.updated"])
def test_error_in_unfinished_call_is_rejected(kind: str) -> None:
    proof = evidence()
    item = cast("dict[str, object]", sequence()[0]["item"])
    pending = {**item, "status": "in_progress", "result": None}
    if kind == "item.updated":
        proof.feed({"type": "item.started", "item": pending})
    with pytest.raises(ValueError, match="tool_failed"):
        proof.feed({"type": kind, "item": {**pending, "error": {"message": "SECRET"}}})


@pytest.mark.parametrize("first_type", ["mcp_tool_call", "agent_message"])
def test_item_id_cannot_change_type(first_type: str) -> None:
    proof = evidence()
    mcp = sequence()[0]
    ordinary: dict[str, object] = {
        "type": "item.completed",
        "item": {"type": "agent_message", "id": "0", "text": "SECRET"},
    }
    if first_type == "mcp_tool_call":
        proof.feed(mcp)
        subsequent = ordinary
    else:
        proof.feed(ordinary)
        subsequent = mcp
    with pytest.raises(ValueError, match="lifecycle_error"):
        proof.feed(subsequent)


def test_ordinary_completion_cannot_repeat() -> None:
    proof = evidence()
    value = {"type": "item.completed", "item": {"type": "reasoning", "id": "reason"}}
    proof.feed(value)
    with pytest.raises(ValueError, match="lifecycle_error"):
        proof.feed(value)
