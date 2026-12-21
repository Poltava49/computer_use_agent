# Copyright 2026 Computer Use Agent contributors

from itertools import product

import pytest

from computer_use_agent import Status
from computer_use_agent.contracts import ActionResult, ObserveRequest, SetCheckedRequest

ID = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
ROWS = [
    ("completed", True, "applied", "confirmed"),
    ("completed", True, "not_sent", "already_set"),
    *[
        ("failed", False, "not_sent", r)
        for r in (
            "denied",
            "stale",
            "target_changed",
            "busy",
            "unsupported",
            "pending_review",
        )
    ],
    ("cancelled", False, "not_sent", "cancelled"),
    ("cancelled", False, "unknown", "cancelled"),
    ("unverified", False, "unknown", "timeout"),
    ("limit_reached", False, "not_sent", "budget"),
    ("failed", False, "not_applied", "rejected"),
    ("unverified", False, "unknown", "mismatch"),
]


def test_requests_roundtrip() -> None:
    assert ObserveRequest.from_dict({}).to_dict() == {}
    data = {"snapshot_id": ID, "element_id": ID, "desired": True}
    assert SetCheckedRequest.from_dict(data).to_dict() == data


@pytest.mark.parametrize("value", [None, [], {"extra": True}])
def test_bad_observe(value: object) -> None:
    with pytest.raises(ValueError, match="Invalid contract"):
        ObserveRequest.from_dict(value)


@pytest.mark.parametrize("field", ["snapshot_id", "element_id", "desired"])
@pytest.mark.parametrize("value", [None, 1, [], "", "TRUE"])
def test_bad_request_fields(field: str, value: object) -> None:
    data: dict[str, object] = {"snapshot_id": ID, "element_id": ID, "desired": True}
    data[field] = value
    with pytest.raises(ValueError, match="Invalid contract"):
        SetCheckedRequest.from_dict(data)


@pytest.mark.parametrize(
    "value", [ID.upper(), ID.replace("-", ""), "00000000-0000-4000-0000-000000000000"]
)
def test_noncanonical_uuid(value: str) -> None:
    with pytest.raises(ValueError, match="Invalid contract"):
        SetCheckedRequest(value, ID, desired=True)


def test_closed_request() -> None:
    for data in (
        {},
        {"snapshot_id": ID, "element_id": ID, "desired": True, "verified": True},
    ):
        with pytest.raises(ValueError, match="Invalid contract"):
            SetCheckedRequest.from_dict(data)


@pytest.mark.parametrize(("status", "verified", "effect", "reason"), ROWS)
def test_result_roundtrip(
    status: str, *, verified: bool, effect: str, reason: str
) -> None:
    data = {"status": status, "verified": verified, "effect": effect, "reason": reason}
    result = ActionResult.from_dict(data)
    assert result.to_dict() == data
    assert result.status == Status(status)


def test_result_matrix() -> None:
    allowed = set(ROWS)
    for status, verified, effect, reason in product(
        [x.value for x in Status],
        [True, False],
        ["applied", "not_sent", "unknown", "not_applied"],
        sorted({r[3] for r in ROWS}),
    ):
        if (status, verified, effect, reason) not in allowed:
            with pytest.raises(ValueError, match="Invalid contract"):
                ActionResult(
                    status=Status(status),
                    verified=verified,
                    effect=effect,
                    reason=reason,
                )


@pytest.mark.parametrize(
    "data",
    [
        {},
        {
            "status": "completed",
            "verified": 1,
            "effect": "applied",
            "reason": "confirmed",
        },
        {
            "status": "completed",
            "verified": True,
            "effect": "applied",
            "reason": "confirmed",
            "extra": False,
        },
    ],
)
def test_invalid_result_shape(data: dict[str, object]) -> None:
    with pytest.raises(ValueError, match="Invalid contract"):
        ActionResult.from_dict(data)
