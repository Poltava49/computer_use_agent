# Copyright 2026 Computer Use Agent contributors

from dataclasses import FrozenInstanceError
from itertools import product

import pytest

from computer_use_agent import Status
from computer_use_agent.application_launch_contracts import (
    LaunchOffer,
    LaunchRequest,
    LaunchResult,
)

ID = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
ROWS = [
    ("completed", True, "applied", "launch_confirmed"),
    ("completed", True, "not_sent", "already_running"),
    *[
        ("failed", False, "not_sent", reason)
        for reason in (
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
    ("unverified", False, "unknown", "mismatch"),
    ("failed", False, "not_applied", "rejected"),
    ("limit_reached", False, "not_sent", "budget"),
]


class StringSubclass(str):
    __slots__ = ()


class IntSubclass(int):
    pass


class DictSubclass(dict[str, object]):
    pass


@pytest.mark.parametrize("contract", [LaunchRequest, LaunchOffer])
def test_input_roundtrip_and_frozen(
    contract: type[LaunchRequest] | type[LaunchOffer],
) -> None:
    data: dict[str, object] = {"launch_id": ID}
    if contract is LaunchOffer:
        data["ttl_ms"] = 10000
    instance = contract(**data)
    assert contract.from_dict(data) == instance
    first, second = instance.to_dict(), instance.to_dict()
    assert first == second == data
    assert first is not second
    first["launch_id"] = "secret"
    assert instance.to_dict() == data
    with pytest.raises(FrozenInstanceError):
        instance.launch_id = "secret"  # type: ignore[misc]


@pytest.mark.parametrize("contract", [LaunchRequest, LaunchOffer])
@pytest.mark.parametrize(
    "value",
    [
        None,
        1,
        True,
        [],
        {},
        b"secret",
        "secret",
        ID.upper(),
        ID.replace("-", ""),
        "{" + ID + "}",
        "urn:uuid:" + ID,
        "bd3d8585-be45-3fdc-bcbe-62e887db2151",
        "bd3d8585-be45-4fdc-7cbe-62e887db2151",
        StringSubclass(ID),
    ],
)
def test_invalid_identifier_both_paths(
    contract: type[LaunchRequest] | type[LaunchOffer] | type[LaunchResult],
    value: object,
) -> None:
    data: dict[str, object] = {"launch_id": value}
    if contract is LaunchOffer:
        data["ttl_ms"] = 10000
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        contract(**data)
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        contract.from_dict(data)


@pytest.mark.parametrize(
    "value", [None, True, False, 0, 9999, 10001, 10000.0, "10000", IntSubclass(10000)]
)
def test_offer_strict_ttl(value: object) -> None:
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchOffer(ID, value)
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchOffer.from_dict({"launch_id": ID, "ttl_ms": value})


@pytest.mark.parametrize(
    ("contract", "data"),
    [
        (LaunchRequest, {"launch_id": ID}),
        (LaunchOffer, {"launch_id": ID, "ttl_ms": 10000}),
        (
            LaunchResult,
            {
                "status": "completed",
                "verified": True,
                "effect": "applied",
                "reason": "launch_confirmed",
            },
        ),
    ],
)
def test_closed_shapes(
    contract: type[LaunchRequest] | type[LaunchOffer] | type[LaunchResult],
    data: dict[str, object],
) -> None:
    invalid: list[object] = [
        None,
        [],
        (),
        DictSubclass(data),
        dict(data, extra="marker"),
    ]
    invalid.extend(
        {key: value for key, value in data.items() if key != missing}
        for missing in data
    )
    for value in invalid:
        with pytest.raises(ValueError, match=r"^Invalid contract$"):
            contract.from_dict(value)
    direct = dict(data)
    if contract is LaunchResult:
        direct["status"] = Status.COMPLETED
    for missing in direct:
        with pytest.raises(ValueError, match=r"^Invalid contract$"):
            contract(**{key: value for key, value in direct.items() if key != missing})
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        contract(**dict(direct, extra=True))


@pytest.mark.parametrize(("status", "verified", "effect", "reason"), ROWS)
def test_result_rows(status: str, *, verified: bool, effect: str, reason: str) -> None:
    data = {"status": status, "verified": verified, "effect": effect, "reason": reason}
    instance = LaunchResult(
        status=Status(status), verified=verified, effect=effect, reason=reason
    )
    assert LaunchResult.from_dict(data) == instance
    first, second = instance.to_dict(), instance.to_dict()
    assert first == second == data
    assert first is not second
    first["verified"] = not verified
    assert instance.to_dict() == data
    with pytest.raises(FrozenInstanceError):
        instance.verified = not verified  # type: ignore[misc]


def test_all_other_result_combinations_rejected() -> None:
    allowed = set(ROWS)
    reasons = {row[3] for row in ROWS} | {
        "confirmed",
        "already_set",
        "budget",
        "secret",
    }
    for status, verified, effect, reason in product(
        [entry.value for entry in Status],
        [True, False],
        ["applied", "not_sent", "unknown", "not_applied"],
        sorted(reasons),
    ):
        if (status, verified, effect, reason) in allowed:
            continue
        data = {
            "status": status,
            "verified": verified,
            "effect": effect,
            "reason": reason,
        }
        with pytest.raises(ValueError, match=r"^Invalid contract$"):
            LaunchResult.from_dict(data)
        with pytest.raises(ValueError, match=r"^Invalid contract$"):
            LaunchResult(
                status=Status(status), verified=verified, effect=effect, reason=reason
            )


@pytest.mark.parametrize("field", ["status", "verified", "effect", "reason"])
@pytest.mark.parametrize(
    "value", [None, 1, 0, [], {}, "secret", StringSubclass("applied")]
)
def test_result_bad_field_types(field: str, value: object) -> None:
    wire: dict[str, object] = {
        "status": "completed",
        "verified": True,
        "effect": "applied",
        "reason": "launch_confirmed",
    }
    wire[field] = value
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchResult.from_dict(wire)
    direct = dict(wire, status=Status.COMPLETED)
    direct[field] = value
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchResult(**direct)


def test_status_boundary_and_string_subclasses() -> None:
    data: dict[str, object] = {
        "status": "completed",
        "verified": True,
        "effect": "applied",
        "reason": "launch_confirmed",
    }
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchResult(**data)
    data["status"] = Status.COMPLETED
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchResult.from_dict(data)
    for field in ("status", "effect", "reason"):
        wire = dict(data, status="completed")
        wire[field] = StringSubclass(str(wire[field]))
        with pytest.raises(ValueError, match=r"^Invalid contract$"):
            LaunchResult.from_dict(wire)
        if field != "status":
            wire["status"] = Status.COMPLETED
            with pytest.raises(ValueError, match=r"^Invalid contract$"):
                LaunchResult(**wire)


@pytest.mark.parametrize("contract", [LaunchRequest, LaunchOffer, LaunchResult])
def test_generic_argument_errors(
    contract: type[LaunchRequest] | type[LaunchOffer] | type[LaunchResult],
) -> None:
    for args, kwargs in (
        ((), {"private-marker": "private-value"}),
        (("private-value",) * 5, {}),
        ((ID,), {"launch_id": ID}),
    ):
        with pytest.raises(ValueError, match=r"^Invalid contract$"):
            contract(*args, **kwargs)


def test_result_is_keyword_only() -> None:
    with pytest.raises(ValueError, match=r"^Invalid contract$"):
        LaunchResult(*(Status.COMPLETED, True, "applied", "launch_confirmed"))
