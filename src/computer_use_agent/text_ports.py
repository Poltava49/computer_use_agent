# Copyright 2026 Computer Use Agent contributors

"""Private text capabilities and ports; never serialize application content."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Never, Protocol

if TYPE_CHECKING:
    from computer_use_agent.native_dispatch import (
        DispatchDenied,
        DispatchPermit,
        TextSubject,
    )

from computer_use_agent.text_contracts import TextProposal

MAX_BASELINE_SCALARS = 65536
MAX_BASELINE_BYTES = 262144
TTL_MS = 10000
_SURROGATE_START = 0xD800
_SURROGATE_END = 0xDFFF


def invalid() -> Never:
    """Reject malformed private contracts without including caller data."""
    message = "Invalid text execution contract"
    raise ValueError(message) from None


@dataclass(frozen=True, eq=False)
class TextIdentity:
    """A trusted owner-minted token for one retained target, compared by identity."""


@dataclass(frozen=True)
class TextTargetInfo:
    """Private fresh metadata; no labels or application content."""

    identity: TextIdentity = field(repr=False)
    role: str
    enabled: bool
    writable: bool
    protected: bool
    supported: bool

    def __post_init__(self) -> None:
        """Reject coercion before crossing a core boundary."""
        if (
            type(self.identity) is not TextIdentity
            or type(self.role) is not str
            or self.role not in {"text_field", "text_area", "other"}
            or any(
                type(value) is not bool
                for value in (
                    self.enabled,
                    self.writable,
                    self.protected,
                    self.supported,
                )
            )
        ):
            invalid()

    def usable(self) -> bool:
        """Require explicitly writable unprotected plain text."""
        return (
            self.enabled
            and self.writable
            and self.supported
            and not self.protected
            and self.role in {"text_field", "text_area"}
        )


@dataclass(frozen=True)
class TextReading:
    """A complete bounded private scalar string, never a truncated prefix."""

    info: TextTargetInfo
    text: str = field(repr=False)

    def __post_init__(self) -> None:
        """Check semantics before accepting content; retain no raw error context."""
        if (
            type(self.info) is not TextTargetInfo
            or not self.info.usable()
            or type(self.text) is not str
            or len(self.text) > MAX_BASELINE_SCALARS
            or any(
                _SURROGATE_START <= ord(char) <= _SURROGATE_END for char in self.text
            )
        ):
            invalid()
        if len(self.text.encode("utf-8")) > MAX_BASELINE_BYTES:
            invalid()


@dataclass(frozen=True)
class ApprovalRequest:
    """Exact local-only approval subject; nonce and owner are not client inputs."""

    identity: TextIdentity = field(repr=False)
    baseline: str = field(repr=False)
    desired_text: str = field(repr=False)
    nonce: object = field(repr=False)
    owner: object = field(repr=False)
    generation: int = field(repr=False)
    ttl_ms: int = TTL_MS

    def __post_init__(self) -> None:
        """Reject invalid local approval subjects without normalizing strings."""
        if (
            type(self.identity) is not TextIdentity
            or type(self.generation) is not int
            or self.generation < 0
            or type(self.ttl_ms) is not int
            or self.ttl_ms != TTL_MS
            or type(self.nonce) is not object
            or type(self.owner) is not object
        ):
            invalid()
        # Proposal validates desired text independently of baseline acquisition.
        identifier = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
        TextProposal(identifier, identifier, self.desired_text)
        TextReading(
            TextTargetInfo(
                self.identity,
                "text_field",
                enabled=True,
                writable=True,
                protected=False,
                supported=True,
            ),
            self.baseline,
        )


@dataclass(frozen=True)
class TextGrant:
    """A local decision that permits only its exact request's one plan issue."""

    request: ApprovalRequest = field(repr=False)

    def __post_init__(self) -> None:
        """Keep forged or mistyped request shapes outside the core."""
        if type(self.request) is not ApprovalRequest:
            invalid()


class TargetProbe(Protocol):
    """Read target metadata without capturing text."""

    async def inspect(self) -> TextTargetInfo:
        """Return metadata for the exact retained target."""
        ...


class TextReader(Protocol):
    """Read complete bounded text only after checking protection and semantics."""

    async def read(self, identity: TextIdentity) -> TextReading:
        """Return a fresh reading of the exact identity, without caching."""
        ...


class TextWriter(Protocol):
    """Claim once at final dispatch; False guarantees no application."""

    async def write(
        self, subject: "TextSubject", permit: "DispatchPermit"
    ) -> "bool | DispatchDenied":
        """ACK is not proof; every queue must carry the mandatory permit."""
        ...


class LocalApproval(Protocol):
    """Trusted local owner alone can grant and revoke an exact approval."""

    async def request(self, request: ApprovalRequest) -> TextGrant | None:
        """Wait for a local decision, without accessing the writer."""
        ...

    def valid(self, grant: TextGrant) -> bool:
        """Check revocation; issue consumption does not make this False."""
        ...


class TextPolicy(Protocol):
    """Live synchronous admission and dispatch policy."""

    def allowed(self) -> bool:
        """Return the current read/write permission."""
        ...


class Clock(Protocol):
    """Trusted injectable monotonic clock."""

    def __call__(self) -> float:
        """Return monotonic elapsed seconds."""
        ...


class TextTargetChangedError(Exception):
    """The retained target was lost; never resolve a replacement."""
