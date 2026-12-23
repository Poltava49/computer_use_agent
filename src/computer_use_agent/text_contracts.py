# Copyright 2026 Computer Use Agent contributors

"""Closed immutable contracts for explicitly proposed text replacement."""

from dataclasses import dataclass, field
from typing import Never
from uuid import RFC_4122, UUID

from computer_use_agent import Status

_NAMES = ("status", "verified", "effect", "reason")
_MAX_SCALARS = 4096
_MAX_BYTES = 16384
_TTL_MS = 10000
_UUID_VERSION = 4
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
                "content_changed",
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


def _invalid() -> Never:
    message = "Invalid text contract"
    raise ValueError(message) from None


def _fields(value: object, names: tuple[str, ...]) -> dict[str, object]:
    if type(value) is not dict or set(value) != set(names):
        _invalid()
    return {name: value[name] for name in names}


def _arguments(
    names: tuple[str, ...], args: tuple[object, ...], kwargs: dict[str, object]
) -> dict[str, object]:
    if len(args) > len(names) or set(names[: len(args)]) & kwargs.keys():
        _invalid()
    return _fields(dict(zip(names, args, strict=False)) | kwargs, names)


def _identifier(value: object) -> str:
    if type(value) is not str:
        _invalid()
    try:
        parsed = UUID(value)
    except ValueError:
        _invalid()
    if (
        parsed.version != _UUID_VERSION
        or parsed.variant != RFC_4122
        or str(parsed) != value
    ):
        _invalid()
    return value


def _text(value: object) -> str:
    if type(value) is not str or len(value) > _MAX_SCALARS:
        _invalid()
    try:
        size = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        _invalid()
    if size > _MAX_BYTES:
        _invalid()
    return value


@dataclass(frozen=True, init=False)
class TextProposal:
    """An exact desired value and opaque snapshot-local target references."""

    snapshot_id: str = field(repr=False)
    element_id: str = field(repr=False)
    desired_text: str = field(repr=False)

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Validate direct calls without reflecting untrusted arguments in errors."""
        data = _arguments(("snapshot_id", "element_id", "desired_text"), args, kwargs)
        object.__setattr__(self, "snapshot_id", _identifier(data["snapshot_id"]))
        object.__setattr__(self, "element_id", _identifier(data["element_id"]))
        object.__setattr__(self, "desired_text", _text(data["desired_text"]))

    @classmethod
    def from_dict(cls, value: object) -> "TextProposal":
        """Parse an exact closed object without coercion."""
        return cls(**_fields(value, ("snapshot_id", "element_id", "desired_text")))

    def to_dict(self) -> dict[str, object]:
        """Return a fresh exact wire object."""
        return {
            "snapshot_id": self.snapshot_id,
            "element_id": self.element_id,
            "desired_text": self.desired_text,
        }


@dataclass(frozen=True, init=False)
class TextApplyRequest:
    """Refer to a prepared plan without granting approval."""

    plan_id: str = field(repr=False)

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Reject missing, extra and mistyped arguments with a safe error."""
        data = _arguments(("plan_id",), args, kwargs)
        object.__setattr__(self, "plan_id", _identifier(data["plan_id"]))

    @classmethod
    def from_dict(cls, value: object) -> "TextApplyRequest":
        """Parse a closed plan reference."""
        return cls(**_fields(value, ("plan_id",)))

    def to_dict(self) -> dict[str, object]:
        """Return a fresh plan reference."""
        return {"plan_id": self.plan_id}


@dataclass(frozen=True, init=False)
class PreparedTextPlan:
    """A preparation receipt, never approval or a successful action result."""

    plan_id: str = field(repr=False)
    ttl_ms: int

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Validate the exact fixed lifetime and opaque identifier."""
        data = _arguments(("plan_id", "ttl_ms"), args, kwargs)
        plan_id = _identifier(data["plan_id"])
        ttl_ms = data["ttl_ms"]
        if type(ttl_ms) is not int or ttl_ms != _TTL_MS:
            _invalid()
        object.__setattr__(self, "plan_id", plan_id)
        object.__setattr__(self, "ttl_ms", ttl_ms)

    @classmethod
    def from_dict(cls, value: object) -> "PreparedTextPlan":
        """Parse a closed receipt without implicit approval fields."""
        return cls(**_fields(value, ("plan_id", "ttl_ms")))

    def to_dict(self) -> dict[str, object]:
        """Return a fresh receipt containing no permission or text."""
        return {"plan_id": self.plan_id, "ttl_ms": self.ttl_ms}


@dataclass(frozen=True, init=False)
class TextActionResult:
    """One of the fifteen permitted terminal text action outcomes."""

    status: Status
    verified: bool
    effect: str
    reason: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Reject untyped and contradictory outcomes before storing fields."""
        data = _arguments(_NAMES, args, kwargs)
        if (
            type(data["status"]) is not Status
            or type(data["verified"]) is not bool
            or type(data["effect"]) is not str
            or type(data["reason"]) is not str
        ):
            _invalid()
        if tuple(data[name] for name in _NAMES) not in _OUTCOMES:
            _invalid()
        for name in _NAMES:
            object.__setattr__(self, name, data[name])

    @classmethod
    def from_dict(cls, value: object) -> "TextActionResult":
        """Parse a wire status string and reject all non-table combinations."""
        data = _fields(value, _NAMES)
        if type(data["status"]) is not str:
            _invalid()
        try:
            data["status"] = Status(data["status"])
        except ValueError:
            _invalid()
        return cls(**data)

    def to_dict(self) -> dict[str, object]:
        """Return a fresh stable wire representation without application text."""
        return {
            "status": self.status.value,
            "verified": self.verified,
            "effect": self.effect,
            "reason": self.reason,
        }
