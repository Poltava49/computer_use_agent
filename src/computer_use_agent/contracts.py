# Copyright 2026 Computer Use Agent contributors

"""Closed data contracts for desktop observations and verified outcomes."""

from dataclasses import dataclass
from uuid import RFC_4122, UUID

from computer_use_agent import Status

_UUID_VERSION = 4
_ERROR = "Invalid contract"


def _fields(value: object, names: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != names:
        raise ValueError(_ERROR)
    return {name: value[name] for name in names}


def _identifier(value: str) -> None:
    if type(value) is not str:
        raise ValueError(_ERROR)
    try:
        parsed = UUID(value)
    except ValueError:
        raise ValueError(_ERROR) from None
    if (
        parsed.version != _UUID_VERSION
        or parsed.variant != RFC_4122
        or str(parsed) != value
    ):
        raise ValueError(_ERROR)


@dataclass(frozen=True)
class ObserveRequest:
    """An observation has no client-controlled parameters."""

    @classmethod
    def from_dict(cls, value: object) -> "ObserveRequest":
        """Validate a closed empty object."""
        _fields(value, set())
        return cls()

    def to_dict(self) -> dict[str, object]:
        """Return a fresh JSON object."""
        return {}


@dataclass(frozen=True)
class SetCheckedRequest:
    """Identify a snapshot and element and request an explicit boolean state."""

    snapshot_id: str
    element_id: str
    desired: bool

    def __post_init__(self) -> None:
        """Validate direct construction as strictly as deserialization."""
        _identifier(self.snapshot_id)
        _identifier(self.element_id)
        if type(self.desired) is not bool:
            raise ValueError(_ERROR)

    @classmethod
    def from_dict(cls, value: object) -> "SetCheckedRequest":
        """Reject missing fields, extras and type coercion."""
        data = _fields(value, {"snapshot_id", "element_id", "desired"})
        snapshot_id, element_id, desired = (
            data["snapshot_id"],
            data["element_id"],
            data["desired"],
        )
        if (
            not isinstance(snapshot_id, str)
            or not isinstance(element_id, str)
            or type(desired) is not bool
        ):
            raise ValueError(_ERROR)
        return cls(snapshot_id, element_id, desired)

    def to_dict(self) -> dict[str, object]:
        """Serialize public fields only."""
        return {
            "snapshot_id": self.snapshot_id,
            "element_id": self.element_id,
            "desired": self.desired,
        }


_OUTCOMES = frozenset(
    {
        (Status.COMPLETED, True, "applied", "confirmed"),
        (Status.COMPLETED, True, "not_sent", "already_set"),
        *[
            (Status.FAILED, False, "not_sent", reason)
            for reason in (
                "denied",
                "stale",
                "target_changed",
                "busy",
                "unsupported",
                "pending_review",
            )
        ],
        (Status.CANCELLED, False, "not_sent", "cancelled"),
        (Status.CANCELLED, False, "unknown", "cancelled"),
        (Status.UNVERIFIED, False, "unknown", "timeout"),
        (Status.LIMIT_REACHED, False, "not_sent", "budget"),
        (Status.FAILED, False, "not_applied", "rejected"),
        (Status.UNVERIFIED, False, "unknown", "mismatch"),
    }
)


@dataclass(frozen=True, kw_only=True)
class ActionResult:
    """One of the fourteen permitted terminal outcomes."""

    status: Status
    verified: bool
    effect: str
    reason: str

    def __post_init__(self) -> None:
        """Reject contradictory or untyped outcomes."""
        if (
            type(self.status) is not Status
            or type(self.verified) is not bool
            or type(self.effect) is not str
            or type(self.reason) is not str
        ):
            raise ValueError(_ERROR)
        if (self.status, self.verified, self.effect, self.reason) not in _OUTCOMES:
            raise ValueError(_ERROR)

    @classmethod
    def from_dict(cls, value: object) -> "ActionResult":
        """Parse a JSON object without converting booleans or enum instances."""
        data = _fields(value, {"status", "verified", "effect", "reason"})
        status, verified, effect, reason = (
            data["status"],
            data["verified"],
            data["effect"],
            data["reason"],
        )
        if (
            type(status) is not str
            or type(verified) is not bool
            or type(effect) is not str
            or type(reason) is not str
        ):
            raise ValueError(_ERROR)
        try:
            parsed = Status(status)
        except ValueError:
            raise ValueError(_ERROR) from None
        return cls(status=parsed, verified=verified, effect=effect, reason=reason)

    def to_dict(self) -> dict[str, object]:
        """Return the stable JSON wire representation."""
        return {
            "status": self.status.value,
            "verified": self.verified,
            "effect": self.effect,
            "reason": self.reason,
        }
