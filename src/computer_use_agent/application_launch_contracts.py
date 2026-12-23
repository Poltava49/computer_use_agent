# Copyright 2026 Computer Use Agent contributors

"""Closed data contracts for independently verified application launch outcomes."""

from dataclasses import dataclass
from uuid import RFC_4122, UUID

from computer_use_agent import Status

_ERROR = "Invalid contract"
_TTL_MS = 10000
_UUID_VERSION = 4


def _fields(value: object, names: set[str]) -> dict[str, object]:
    if type(value) is not dict or set(value) != names:
        raise ValueError(_ERROR)
    return {name: value[name] for name in names}


def _arguments(
    args: tuple[object, ...], kwargs: dict[str, object], names: tuple[str, ...]
) -> dict[str, object]:
    if len(args) > len(names) or any(name in kwargs for name in names[: len(args)]):
        raise ValueError(_ERROR)
    return _fields(dict(zip(names, args, strict=False)) | kwargs, set(names))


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


@dataclass(frozen=True, init=False)
class LaunchRequest:
    """Request use of one locally granted opaque launch capability."""

    launch_id: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Validate the complete argument shape without exposing rejected input."""
        data = _arguments(args, kwargs, ("launch_id",))
        launch_id = data["launch_id"]
        if type(launch_id) is not str:
            raise ValueError(_ERROR)
        _identifier(launch_id)
        object.__setattr__(self, "launch_id", launch_id)

    @classmethod
    def from_dict(cls, value: object) -> "LaunchRequest":
        """Parse an exact public object."""
        data = _fields(value, {"launch_id"})
        launch_id = data["launch_id"]
        if type(launch_id) is not str:
            raise ValueError(_ERROR)
        return cls(launch_id)

    def to_dict(self) -> dict[str, object]:
        """Return a fresh JSON object without local target details."""
        return {"launch_id": self.launch_id}


@dataclass(frozen=True, init=False)
class LaunchOffer:
    """Expose only an opaque capability and its fixed advertised lifetime."""

    launch_id: str
    ttl_ms: int

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Validate fields without starting or extending a lifetime."""
        data = _arguments(args, kwargs, ("launch_id", "ttl_ms"))
        launch_id, ttl_ms = data["launch_id"], data["ttl_ms"]
        if type(launch_id) is not str or type(ttl_ms) is not int or ttl_ms != _TTL_MS:
            raise ValueError(_ERROR)
        _identifier(launch_id)
        object.__setattr__(self, "launch_id", launch_id)
        object.__setattr__(self, "ttl_ms", ttl_ms)

    @classmethod
    def from_dict(cls, value: object) -> "LaunchOffer":
        """Reject missing fields, extras and type coercion."""
        data = _fields(value, {"launch_id", "ttl_ms"})
        launch_id, ttl_ms = data["launch_id"], data["ttl_ms"]
        if type(launch_id) is not str or type(ttl_ms) is not int:
            raise ValueError(_ERROR)
        return cls(launch_id, ttl_ms)

    def to_dict(self) -> dict[str, object]:
        """Return only public fields in a fresh JSON object."""
        return {"launch_id": self.launch_id, "ttl_ms": self.ttl_ms}


_OUTCOMES = frozenset(
    {
        (Status.COMPLETED, True, "applied", "launch_confirmed"),
        (Status.COMPLETED, True, "not_sent", "already_running"),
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
        (Status.UNVERIFIED, False, "unknown", "mismatch"),
        (Status.FAILED, False, "not_applied", "rejected"),
        (Status.LIMIT_REACHED, False, "not_sent", "budget"),
    }
)


@dataclass(frozen=True, init=False)
class LaunchResult:
    """One of fourteen terminal outcomes; construction does not verify the OS."""

    status: Status
    verified: bool
    effect: str
    reason: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        """Reject contradictory outcomes and implicit conversions."""
        if args:
            raise ValueError(_ERROR)
        data = _arguments((), kwargs, ("status", "verified", "effect", "reason"))
        status, verified, effect, reason = (
            data["status"],
            data["verified"],
            data["effect"],
            data["reason"],
        )
        if (
            type(status) is not Status
            or type(verified) is not bool
            or type(effect) is not str
            or type(reason) is not str
        ):
            raise ValueError(_ERROR)
        if (status, verified, effect, reason) not in _OUTCOMES:
            raise ValueError(_ERROR)
        for name, value in data.items():
            object.__setattr__(self, name, value)

    @classmethod
    def from_dict(cls, value: object) -> "LaunchResult":
        """Parse strict wire fields using the existing Status vocabulary."""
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
        """Return a fresh stable JSON representation."""
        return {
            "status": self.status.value,
            "verified": self.verified,
            "effect": self.effect,
            "reason": self.reason,
        }
