# Copyright 2026 Computer Use Agent contributors

from dataclasses import FrozenInstanceError, fields
from itertools import product
from uuid import uuid1, uuid4

import pytest

from computer_use_agent import Status
from computer_use_agent.text_contracts import (
    PreparedTextPlan,
    TextActionResult,
    TextApplyRequest,
    TextProposal,
)

SNAPSHOT = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
ELEMENT = "1fa4120e-191e-48f4-a7b6-cd5f30bad122"
PROPOSAL = {"snapshot_id": SNAPSHOT, "element_id": ELEMENT, "desired_text": "text"}
OUTCOMES = [
    ("completed", True, "applied", "confirmed"),
    ("completed", True, "not_sent", "already_set"),
    *[
        ("failed", False, "not_sent", reason)
        for reason in (
            "denied",
            "stale",
            "target_changed",
            "busy",
            "unsupported",
            "pending_review",
            "content_changed",
        )
    ],
    ("cancelled", False, "not_sent", "cancelled"),
    ("cancelled", False, "unknown", "cancelled"),
    ("unverified", False, "unknown", "timeout"),
    ("limit_reached", False, "not_sent", "budget"),
    ("failed", False, "not_applied", "rejected"),
    ("unverified", False, "unknown", "mismatch"),
]
NAMES = ("status", "verified", "effect", "reason")


class StringSubclass(str):
    __slots__ = ()


class IntSubclass(int):
    pass


class DictSubclass(dict[str, object]):
    pass


@pytest.mark.parametrize(
    "text",
    ["", " \t\r\n\x00 ", "e\u0301", "é", "a" * 4096, "🦊" * 4096],
)
def test_exact_text_roundtrip(text: str) -> None:
    data = PROPOSAL | {"desired_text": text}
    direct = TextProposal(**data)
    parsed = TextProposal.from_dict(data)
    assert direct == parsed
    assert parsed.desired_text == text
    assert parsed.to_dict() == data
    assert TextProposal(SNAPSHOT, ELEMENT, text) == direct


@pytest.mark.parametrize(
    "text",
    [
        "a" * 4097,
        "🦊" * 4097,
        "\ud800",
        chr(0xDFFF),
        "x\ud800y",
        1,
        None,
        True,
        b"text",
        StringSubclass("text"),
    ],
)
def test_invalid_text(text: object) -> None:
    data = PROPOSAL | {"desired_text": text}
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        TextProposal(**data)
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        TextProposal.from_dict(data)


@pytest.mark.parametrize(
    "identifier",
    [
        "",
        SNAPSHOT.upper(),
        SNAPSHOT.replace("-", ""),
        "{" + SNAPSHOT + "}",
        "urn:uuid:" + SNAPSHOT,
        str(uuid1()),
        "00000000-0000-0000-0000-000000000000",
        SNAPSHOT.replace("-bcbe-", "-7cbe-"),
        None,
        1,
        uuid4(),
        StringSubclass(SNAPSHOT),
    ],
)
def test_invalid_identifiers(identifier: object) -> None:
    for name in ("snapshot_id", "element_id"):
        data = PROPOSAL | {name: identifier}
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            TextProposal(**data)
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            TextProposal.from_dict(data)
    for constructor in (TextApplyRequest, PreparedTextPlan):
        data = {"plan_id": identifier}
        if constructor is PreparedTextPlan:
            data["ttl_ms"] = 10000
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            constructor(**data)
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            constructor.from_dict(data)


@pytest.mark.parametrize(
    "ttl", [True, False, 0, 9999, 10001, 10000.0, "10000", None, IntSubclass(10000)]
)
def test_exact_fixed_ttl(ttl: object) -> None:
    data = {"plan_id": SNAPSHOT, "ttl_ms": ttl}
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        PreparedTextPlan(**data)
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        PreparedTextPlan.from_dict(data)


@pytest.mark.parametrize("outcome", OUTCOMES)
def test_full_outcome_table(outcome: tuple[str, bool, str, str]) -> None:
    data = dict(zip(NAMES, outcome, strict=True))
    parsed = TextActionResult.from_dict(data)
    assert parsed.to_dict() == data
    assert TextActionResult(Status(outcome[0]), *outcome[1:]) == parsed


def test_forbid_every_other_outcome_combination() -> None:
    for outcome in product(
        [status.value for status in Status],
        (True, False),
        ("applied", "not_sent", "not_applied", "unknown"),
        sorted({item[3] for item in OUTCOMES}),
    ):
        if outcome in OUTCOMES:
            continue
        data = dict(zip(NAMES, outcome, strict=True))
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            TextActionResult.from_dict(data)
        data["status"] = Status(outcome[0])
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            TextActionResult(**data)


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("status", "completed"),
        ("status", None),
        ("verified", 1),
        ("verified", "true"),
        ("effect", StringSubclass("applied")),
        ("effect", []),
        ("reason", StringSubclass("confirmed")),
        ("reason", {}),
    ],
)
def test_direct_outcome_types(field: str, bad: object) -> None:
    data: dict[str, object] = {
        "status": Status.COMPLETED,
        "verified": True,
        "effect": "applied",
        "reason": "confirmed",
    }
    data[field] = bad
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        TextActionResult(**data)
    wire = data | {"status": "completed"}
    if field == "status":
        wire[field] = Status.COMPLETED if bad == "completed" else bad
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        TextActionResult.from_dict(wire)


@pytest.mark.parametrize("status", ["nonsense", StringSubclass("completed")])
def test_wire_status_type_and_value(status: object) -> None:
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        TextActionResult.from_dict(
            {
                "status": status,
                "verified": True,
                "effect": "applied",
                "reason": "confirmed",
            }
        )


@pytest.mark.parametrize(
    ("constructor", "data"),
    [
        (TextProposal, PROPOSAL),
        (TextApplyRequest, {"plan_id": SNAPSHOT}),
        (PreparedTextPlan, {"plan_id": SNAPSHOT, "ttl_ms": 10000}),
        (
            TextActionResult,
            {
                "status": "completed",
                "verified": True,
                "effect": "applied",
                "reason": "confirmed",
            },
        ),
    ],
)
def test_closed_frozen_contracts(
    constructor: type[
        TextProposal | TextApplyRequest | PreparedTextPlan | TextActionResult
    ],
    data: dict[str, object],
) -> None:
    direct = data.copy()
    if constructor is TextActionResult:
        direct["status"] = Status.COMPLETED
    instance = constructor(**direct)
    assert {field.name for field in fields(instance)} == set(data)
    assert instance == constructor.from_dict(data)
    first = instance.to_dict()
    second = instance.to_dict()
    assert first == second == data
    assert first is not second
    first.clear()
    assert instance.to_dict() == data
    name = next(iter(data))
    with pytest.raises(FrozenInstanceError):
        setattr(instance, name, "changed")
    for key in data:
        incomplete = direct.copy()
        del incomplete[key]
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            constructor(**incomplete)
        wire = data.copy()
        del wire[key]
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            constructor.from_dict(wire)
    private_key = "private-extra-key"
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        constructor(**(direct | {private_key: private_key}))
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        constructor.from_dict(data | {private_key: private_key})
    for invalid in (None, [], list(data.items()), DictSubclass(data)):
        with pytest.raises(ValueError, match=r"^Invalid text contract$"):
            constructor.from_dict(invalid)
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        constructor(*direct.values(), "private-extra-value")
    with pytest.raises(ValueError, match=r"^Invalid text contract$"):
        constructor(direct[name], **direct)


def test_private_fields_are_absent_from_repr() -> None:
    marker = "private-text-marker"
    proposal = TextProposal(SNAPSHOT, ELEMENT, marker)
    assert marker not in repr(proposal)
    assert SNAPSHOT not in repr(proposal)
    assert ELEMENT not in repr(proposal)
    assert SNAPSHOT not in repr(TextApplyRequest(SNAPSHOT))
    assert SNAPSHOT not in repr(PreparedTextPlan(SNAPSHOT, 10000))
    assert proposal.to_dict()["desired_text"] == marker
