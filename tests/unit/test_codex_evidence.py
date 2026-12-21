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
