# Copyright 2026 Computer Use Agent contributors

"""Private owner-loop claims; no native operations or ambient authority."""

from __future__ import annotations

import asyncio
import math
import threading
from dataclasses import MISSING, dataclass, field, fields
from typing import TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from collections.abc import Callable

    from computer_use_agent.application_launch import (
        ApplicationReading,
        AssetIdentity,
        LaunchClock,
        LaunchPolicy,
    )
    from computer_use_agent.text_ports import (
        Clock,
        LocalApproval,
        TextGrant,
        TextIdentity,
        TextPolicy,
        TextReading,
        TextTargetInfo,
    )

_ERROR = "Invalid dispatch contract"
_MAX_TICK = 2**63 - 1
_APP_REASONS = frozenset(
    {"cancelled", "denied", "budget", "stale", "target_changed", "unsupported"}
)


def _invalid() -> None:
    raise ValueError(_ERROR) from None


class _Private:
    def __repr__(self) -> str:
        return "<private dispatch state>"


class _Contract(_Private):
    """Reject missing/extra arguments without echoing their names or values."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        shape = tuple(item for item in fields(self) if item.init)  # type: ignore[arg-type]
        if len(args) > len(shape):
            _invalid()
        values = dict(kwargs)
        for item, value in zip(shape, args, strict=False):
            if item.name in values:
                _invalid()
            values[item.name] = value
        if set(values) - {item.name for item in shape}:
            _invalid()
        for item in shape:
            value = values.get(item.name, item.default)
            if value is MISSING:
                _invalid()
            object.__setattr__(self, item.name, value)
        self._validate()

    def _validate(self) -> None:
        pass


def _token(value: object) -> bool:
    return type(value) is object


def _finite(value: object) -> bool:
    if type(value) not in {int, float}:
        return False
    try:
        return math.isfinite(cast("int | float", value))
    except (OverflowError, TypeError):
        return False


@dataclass(frozen=True, repr=False, init=False)
class AppSubject(_Contract):
    """Bind exactly one retained application asset."""

    asset: AssetIdentity
    token: object

    def _validate(self) -> None:
        from computer_use_agent.application_launch import AssetIdentity  # noqa: PLC0415

        if type(self.asset) is not AssetIdentity or not _token(self.token):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class TextSubject(_Contract):
    """Bind an exact approved plan without serializing its content."""

    identity: TextIdentity
    baseline: str
    desired: str
    grant: TextGrant
    plan_token: object
    token: object

    def _validate(self) -> None:
        from computer_use_agent.text_ports import TextGrant  # noqa: PLC0415

        if (
            type(self.grant) is not TextGrant
            or self.grant.request.identity is not self.identity
            or type(self.baseline) is not str
            or type(self.desired) is not str
            or self.grant.request.baseline != self.baseline
            or self.grant.request.desired_text != self.desired
            or not _token(self.plan_token)
            or not _token(self.token)
        ):
            _invalid()


type Subject = AppSubject | TextSubject


@dataclass(frozen=True, repr=False, init=False)
class AppAuthoritySource(_Contract):
    """Keep the original ports on their original event loop."""

    loop: asyncio.AbstractEventLoop
    policy: LaunchPolicy
    clock: LaunchClock

    def _validate(self) -> None:
        if self.loop is not asyncio.get_running_loop():
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class TextAuthoritySource(_Contract):
    """Keep live policy, approval and clock on the owner loop."""

    loop: asyncio.AbstractEventLoop
    policy: TextPolicy
    approval: LocalApproval
    clock: Clock

    def _validate(self) -> None:
        if self.loop is not asyncio.get_running_loop():
            _invalid()


class StopSource(_Private):
    """Latch consumed Event and task cancellation on the owner loop."""

    def __init__(self, event: asyncio.Event | None) -> None:
        """Register observation on the accepted request owner loop."""
        if event is not None and type(event) is not asyncio.Event:
            _invalid()
        self.loop = asyncio.get_running_loop()
        self._event = event
        self._owner_task = asyncio.current_task()
        self._cancel_count = self._owner_task.cancelling() if self._owner_task else 0
        self._stopped = asyncio.Event()
        self._listeners: list[Callable[[], None]] = []
        self._task = asyncio.create_task(self._watch()) if event is not None else None

    async def _watch(self) -> None:
        if self._event is not None:
            await self._event.wait()
            self.cancel()

    def cancelled(self) -> bool:
        """Read only on the owner loop; preserve already consumed pulses."""
        if asyncio.get_running_loop() is not self.loop:
            _invalid()
        if (self._event is not None and self._event.is_set()) or (
            self._owner_task is not None
            and self._owner_task.cancelling() > self._cancel_count
        ):
            self.cancel()
        return self._stopped.is_set()

    def cancel(self) -> None:
        """Irreversibly accept task or Event cancellation."""
        if asyncio.get_running_loop() is not self.loop:
            _invalid()
        self._stopped.set()
        for listener in tuple(self._listeners):
            listener()

    def subscribe(self, listener: Callable[[], None]) -> None:
        """Bind a permit stop latch without exposing the original Event."""
        self._listeners.append(listener)
        if self._stopped.is_set():
            listener()

    async def wait_stopped(self) -> None:
        """Wait without accessing the original Event from a thread."""
        await self._stopped.wait()

    async def close(self) -> None:
        """Release the observer after the retained worker has finished."""
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)


@dataclass(frozen=True, repr=False, init=False)
class NativeInstant(_Contract):
    """An exact bounded tick count in one explicit epoch and domain."""

    domain_token: object
    epoch_token: object
    ticks: int

    def _validate(self) -> None:
        if (
            not _token(self.domain_token)
            or not _token(self.epoch_token)
            or type(self.ticks) is not int
            or not 0 <= self.ticks <= _MAX_TICK
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class NativeDeadlines(_Contract):
    """Keep both original cutoffs in the same concrete native domain."""

    request: NativeInstant
    expiry: NativeInstant

    def _validate(self) -> None:
        if (
            type(self.request) is not NativeInstant
            or type(self.expiry) is not NativeInstant
            or self.request.domain_token is not self.expiry.domain_token
            or self.request.epoch_token is not self.expiry.epoch_token
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class DomainUnavailable(_Contract):
    """Fail closed when no checked clock mapping exists."""

    reason: str = "unavailable"

    def _validate(self) -> None:
        if type(self.reason) is not str or self.reason != "unavailable":
            _invalid()


class ClockBridge(Protocol):
    """Trusted adapter obligation, never proof of an arbitrary converter."""

    @property
    def bound_owner_clock(self) -> object:
        """Return the exact original owner clock object."""
        ...

    @property
    def recognized_domain_token(self) -> object:
        """Return the concrete adapter's recognized native domain token."""
        ...

    @property
    def recognized_epoch_token(self) -> object:
        """Return the concrete adapter's recognized native epoch token."""
        ...

    def translate_owner_deadlines(
        self, deadline: float, expiry: float
    ) -> NativeDeadlines | DomainUnavailable:
        """Translate without extending either original cutoff."""
        ...

    def native_now(self) -> NativeInstant | DomainUnavailable:
        """Read concrete native time without calling the generic owner clock."""
        ...


@dataclass(frozen=True, repr=False, init=False)
class LoopOnlyProfile(_Contract):
    """Explicit loop-only adapter; makes no native timing promise."""


@dataclass(frozen=True, repr=False, init=False)
class NativeProfile(_Contract):
    """Require an explicitly supplied trusted clock bridge."""

    bridge: ClockBridge
    domain_token: object = field(init=False)
    epoch_token: object = field(init=False)

    def _validate(self) -> None:
        try:
            domain = self.bridge.recognized_domain_token
            epoch = self.bridge.recognized_epoch_token
        except Exception:  # noqa: BLE001
            _invalid()
        if not _token(domain) or not _token(epoch):
            _invalid()
        object.__setattr__(self, "domain_token", domain)
        object.__setattr__(self, "epoch_token", epoch)


@dataclass(frozen=True, repr=False, init=False)
class DispatchTicket(_Contract):
    """A unique ready attempt, not authorization."""

    # Each instance itself is the exact owner-bound ticket.


@dataclass(frozen=True, repr=False, init=False)
class AppReady(_Contract):
    """Fresh application evidence from the final queue."""

    ticket: DispatchTicket
    reading: ApplicationReading | None

    def _validate(self) -> None:
        from computer_use_agent.application_launch import ApplicationReading  # noqa: PLC0415

        if type(self.ticket) is not DispatchTicket or (
            self.reading is not None and type(self.reading) is not ApplicationReading
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class TextReady(_Contract):
    """Fresh metadata and optional supported text from one target."""

    ticket: DispatchTicket
    info: TextTargetInfo
    reading: TextReading | None

    def _validate(self) -> None:
        from computer_use_agent.text_ports import TextReading, TextTargetInfo  # noqa: PLC0415

        if (
            type(self.ticket) is not DispatchTicket
            or type(self.info) is not TextTargetInfo
            or (self.reading is not None and type(self.reading) is not TextReading)
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class OwnerLease(_Contract):
    """An owner-minted generation; constructing a lookalike grants nothing."""

    owner: object
    subject: Subject
    generation: int

    def _validate(self) -> None:
        if (
            not _token(self.owner)
            or type(self.subject) not in {AppSubject, TextSubject}
            or type(self.generation) is not int
            or self.generation < 0
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class DispatchGrant(_Contract):
    """A single committed claim, linked to exact ledger state."""

    permit: DispatchPermit
    subject: Subject
    ticket: DispatchTicket
    generation: int
    deadlines: NativeDeadlines | None

    def _validate(self) -> None:
        if (
            type(self.permit) is not DispatchPermit
            or self.subject is not self.permit.subject
            or type(self.ticket) is not DispatchTicket
            or self.ticket is not self.permit.ticket
            or type(self.generation) is not int
            or self.generation < 0
            or (
                self.deadlines is not None
                and type(self.deadlines) is not NativeDeadlines
            )
            or (type(self.permit.profile) is NativeProfile)
            != (self.deadlines is not None)
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class DispatchDenied(_Contract):
    """Proof that this exact unclaimed permit is permanently stopped."""

    permit: DispatchPermit
    ticket: DispatchTicket
    reason: str

    def _validate(self) -> None:
        if (
            type(self.permit) is not DispatchPermit
            or type(self.ticket) is not DispatchTicket
            or self.ticket is not self.permit.ticket
            or type(self.reason) is not str
            or self.reason not in _APP_REASONS | {"content_changed"}
            or (
                self.reason == "content_changed"
                and type(self.permit.subject) is not TextSubject
            )
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class StopReceipt(_Contract):
    """Authoritative closed-or-claimed result, never an unknown ledger phase."""

    permit: DispatchPermit
    phase: str

    def _validate(self) -> None:
        if (
            type(self.permit) is not DispatchPermit
            or type(self.phase) is not str
            or self.phase not in {"STOPPED", "CLAIMED"}
        ):
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class StopUnavailable(_Contract):
    """No authoritative stop proof; retain unknown pending state."""

    reason: str = "unavailable"

    def _validate(self) -> None:
        if type(self.reason) is not str or self.reason != "unavailable":
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class ReadStateUnavailable(_Contract):
    """No authoritative phase proof; never equivalent to denial."""

    reason: str = "unavailable"

    def _validate(self) -> None:
        if type(self.reason) is not str or self.reason != "unavailable":
            _invalid()


@dataclass(frozen=True, repr=False, init=False)
class NativeStatus(_Contract):
    """Thread-safe control snapshot with the grant's required native cutoffs."""

    phase: str
    stopped: bool
    generation: int
    deadlines: NativeDeadlines | None

    def _validate(self) -> None:
        if (
            type(self.phase) is not str
            or self.phase not in {"OPEN", "STOPPED", "CLAIMED"}
            or type(self.stopped) is not bool
            or type(self.generation) is not int
            or self.generation < 0
            or (
                self.deadlines is not None
                and type(self.deadlines) is not NativeDeadlines
            )
        ):
            _invalid()


class DispatchPermit(_Private):
    """One request's shared ledger; generic callbacks stay on owner loop."""

    def __init__(
        self,
        authority: LoopOwnedAuthority,
        subject: Subject,
        lease: OwnerLease,
        *,
        deadline: float,
        expiry: float,
        stop: StopSource,
    ) -> None:
        """Bind one owner-minted request; never construct from client data."""
        self._authority, self._subject, self._lease = authority, subject, lease
        self._deadline, self._expiry, self._stop = deadline, expiry, stop
        self._lock = threading.Lock()
        self._phase = "OPEN"
        self._reason = "unsupported"
        self._grant: DispatchGrant | None = None
        self._denial: DispatchDenied | None = None
        self._revoked = False
        self._control_reason: str | None = None
        self._receipts: list[StopReceipt] = []
        self._ticket = DispatchTicket()
        self._stopped_signal = asyncio.Event()
        stop.subscribe(self._cancel)

    def _cancel(self) -> None:
        self._owner_stop("cancelled")

    @property
    def owner_stop_reason(self) -> str | None:
        """Read explicit owner withdrawal separately from terminal cleanup."""
        with self._lock:
            return self._control_reason

    def _owner_stop(self, reason: str) -> StopReceipt:
        self._check_reason(reason)
        with self._lock:
            if self._control_reason != "cancelled":
                self._control_reason = reason
        return self._seal_ledger(reason)

    @property
    def subject(self) -> Subject:
        """Return the immutable bound subject."""
        return self._subject

    @property
    def ticket(self) -> DispatchTicket:
        """Return the exact bound queue ticket."""
        return self._ticket

    @property
    def profile(self) -> LoopOnlyProfile | NativeProfile:
        """Return the explicitly selected profile without an adapter override."""
        return self._authority.profile

    @property
    def claimed(self) -> bool:
        """Read dispatch truth independently of adapter completion."""
        with self._lock:
            return self._phase == "CLAIMED"

    def stop_unclaimed(self, reason: str) -> StopReceipt:
        """Seal before abandoning a handoff, even from a native thread."""
        return self._seal_ledger(reason)

    def _check_reason(self, reason: str) -> None:
        allowed = _APP_REASONS | (
            {"content_changed"} if type(self.subject) is TextSubject else set()
        )
        if type(reason) is not str or reason not in allowed:
            _invalid()

    def _seal_ledger(self, reason: str) -> StopReceipt:
        self._check_reason(reason)
        with self._lock:
            if self._phase == "OPEN":
                self._phase, self._reason = "STOPPED", reason
            elif self._phase == "STOPPED" and reason == "cancelled":
                self._reason = reason
            self._revoked = True
            receipt = StopReceipt(self, self._phase)
            self._receipts.append(receipt)
        self._authority.source.loop.call_soon_threadsafe(self._stopped_signal.set)
        return receipt

    def authenticates_stop(self, value: object) -> bool:
        """Require the actual exact ledger receipt, never just matching fields."""
        with self._lock:
            return (
                type(value) is StopReceipt
                and value.permit is self
                and any(value is receipt for receipt in self._receipts)
                and value.phase == self._phase
            )

    def accepts_denial(self, value: object) -> bool:
        """Reject fabricated, foreign or claimed-style denial completions."""
        with self._lock:
            return self._phase == "STOPPED" and value is self._denial

    def _deny(self, ticket: DispatchTicket, reason: str) -> DispatchDenied:
        self._seal_ledger(reason)
        with self._lock:
            # A repeated claim after CLAIMED cannot produce absence proof.
            if self._phase == "CLAIMED":
                raise ValueError(_ERROR)
            if self._denial is None:
                self._denial = DispatchDenied(self, ticket, self._reason)
            return self._denial

    def _evidence(self, ready: AppReady | TextReady) -> str | None:
        if type(self.subject) is AppSubject:
            if type(ready) is not AppReady or ready.reading is None:
                return "unsupported"
            if (
                ready.reading.asset is not self.subject.asset
                or ready.reading.instance is not None
            ):
                return "target_changed"
            return None
        return self._text_evidence(ready)

    def _text_evidence(self, ready: AppReady | TextReady) -> str | None:
        subject = self.subject
        if type(ready) is not TextReady or not isinstance(subject, TextSubject):
            return "unsupported"
        if ready.info.identity is not subject.identity:
            return "target_changed"
        if not ready.info.usable():
            return "unsupported"
        reading = ready.reading
        if reading is None or reading.info != ready.info:
            return "unsupported"
        if reading.text != subject.baseline:
            return "content_changed"
        return None

    def _guards(self) -> str | None:
        source = self._authority.source
        if self._stop.cancelled():
            return "cancelled"
        if not self._authority._valid(self._lease):  # noqa: SLF001
            return "denied"
        try:
            if source.policy.allowed() is not True:
                return "denied"
            if type(source) is TextAuthoritySource and (
                type(self.subject) is not TextSubject
                or source.approval.valid(self.subject.grant) is not True
            ):
                return "denied"
        except Exception:  # noqa: BLE001
            return "denied" if type(source) is AppAuthoritySource else "unsupported"
        return self._time_guard()

    def _time_guard(self) -> str | None:
        now = self._authority.source.clock()
        if not _finite(now):
            return "unsupported"
        if now >= self._deadline:
            return "budget"
        if now >= self._expiry:
            return "stale"
        return None

    def _native_deadlines(self) -> NativeDeadlines | DomainUnavailable | None:
        profile = self._authority.profile
        if type(profile) is LoopOnlyProfile:
            return None
        if not isinstance(profile, NativeProfile):
            return DomainUnavailable()
        bridge = profile.bridge
        if bridge.bound_owner_clock is not self._authority.source.clock:
            return DomainUnavailable()
        deadlines = bridge.translate_owner_deadlines(self._deadline, self._expiry)
        if type(deadlines) is not NativeDeadlines or (
            deadlines.request.domain_token is not profile.domain_token
            or deadlines.request.epoch_token is not profile.epoch_token
        ):
            return DomainUnavailable()
        now = bridge.native_now()
        if type(now) is not NativeInstant or (
            now.domain_token is not deadlines.request.domain_token
            or now.epoch_token is not deadlines.request.epoch_token
            or now.ticks >= deadlines.request.ticks
            or now.ticks >= deadlines.expiry.ticks
        ):
            return DomainUnavailable()
        return deadlines

    async def claim(
        self, ready: AppReady | TextReady
    ) -> DispatchGrant | DispatchDenied:
        """Commit once on the owner loop after final fresh checks."""
        if asyncio.get_running_loop() is not self._authority.source.loop:
            _invalid()
        if type(ready) not in {AppReady, TextReady}:
            self.stop_unclaimed("unsupported")
            raise ValueError(_ERROR)
        reason = self._guards()
        if ready.ticket is not self.ticket:
            reason = reason or "unsupported"
        reason = reason or self._evidence(ready)
        deadlines = self._native_deadlines() if reason is None else None
        if type(deadlines) is DomainUnavailable:
            reason = "unsupported"
        # Bridge work is synchronous but may re-enter owner controls.
        reason = self._guards() or reason
        if self._stop.cancelled():
            reason = "cancelled"
        if reason:
            return self._deny(self.ticket, reason)
        return self._commit(ready, cast("NativeDeadlines | None", deadlines))

    def _commit(
        self, ready: AppReady | TextReady, deadlines: NativeDeadlines | None
    ) -> DispatchGrant | DispatchDenied:
        with self._lock:
            if not self._authority._valid(self._lease) and self._phase == "OPEN":  # noqa: SLF001
                self._phase, self._reason = "STOPPED", "denied"
            if self._phase == "CLAIMED":
                raise ValueError(_ERROR)
            if self._phase == "STOPPED":
                if self._denial is None:
                    self._denial = DispatchDenied(self, self.ticket, self._reason)
                return self._denial
            self._phase = "CLAIMED"
            self._grant = DispatchGrant(
                self, self.subject, ready.ticket, self._lease.generation, deadlines
            )
            return self._grant

    def native_status(self, grant: DispatchGrant) -> NativeStatus:
        """Read local control only; never call generic ports from a thread."""
        with self._lock:
            if grant is not self._grant or self._phase != "CLAIMED":
                _invalid()
            return NativeStatus(
                self._phase, self._revoked, self._lease.generation, grant.deadlines
            )

    async def wait_stopped(self) -> None:
        """Wait on owner loop without exposing the original Event."""
        await self._stopped_signal.wait()


class OwnerControl(_Private):
    """Trusted owner-only mint and revoke capability."""

    def __init__(self, authority: LoopOwnedAuthority) -> None:
        """Keep the owner capability separate from worker permits."""
        self._authority = authority
        self._request: RequestControl | None = None

    def current_request(self) -> RequestControl | None:
        """Return an exact bound owner handle without private Session reads."""
        self._authority._on_loop()  # noqa: SLF001
        return self._request

    def _mint(self, subject: Subject) -> OwnerLease:
        authority = self._authority
        authority._on_loop()  # noqa: SLF001
        expected = (
            AppSubject if type(authority.source) is AppAuthoritySource else TextSubject
        )
        if type(subject) is not expected:
            _invalid()
        generation = authority._generations.get(subject.token, 0)  # noqa: SLF001
        lease = OwnerLease(authority._owner_token, subject, generation)  # noqa: SLF001
        authority._leases[id(lease)] = lease  # noqa: SLF001
        return lease

    def mint_app_lease(self, subject: AppSubject) -> OwnerLease:
        """Mint from a trusted accepted application selection."""
        return self._mint(subject)

    def mint_text_lease(self, subject: TextSubject) -> OwnerLease:
        """Mint from an already accepted exact local approval."""
        return self._mint(subject)

    def mint_permit(
        self,
        subject: Subject,
        lease: OwnerLease,
        request_deadline: float,
        expiry: float,
        stop: StopSource,
    ) -> DispatchPermit:
        """Bind original cutoffs and stop source without allowing replacements."""
        authority = self._authority
        authority._on_loop()  # noqa: SLF001
        if (
            not authority._valid(lease)  # noqa: SLF001
            or lease.subject is not subject
            or not _finite(request_deadline)
            or not _finite(expiry)
            or type(stop) is not StopSource
            or stop.loop is not authority.source.loop
        ):
            _invalid()
        permit = DispatchPermit(
            authority,
            subject,
            lease,
            deadline=request_deadline,
            expiry=expiry,
            stop=stop,
        )
        authority._permits.append(permit)  # noqa: SLF001
        self._request = RequestControl(self, permit, lease)
        return permit

    def revoke(self, lease: OwnerLease) -> None:
        """Invalidate a generation permanently and signal its current permits."""
        authority = self._authority
        authority._on_loop()  # noqa: SLF001
        if not authority._valid(lease):  # noqa: SLF001
            return
        authority._generations[lease.subject.token] = lease.generation + 1  # noqa: SLF001
        del authority._leases[id(lease)]  # noqa: SLF001
        for permit in authority._permits:  # noqa: SLF001
            if permit._lease.subject.token is lease.subject.token:  # noqa: SLF001
                permit._owner_stop("denied")  # noqa: SLF001

    def stop(self, permit: DispatchPermit, reason: str) -> StopReceipt:
        """Seal an exact owned request without claiming or retrying."""
        self._authority._on_loop()  # noqa: SLF001
        if type(permit) is not DispatchPermit:
            _invalid()
        permit._check_reason(reason)  # noqa: SLF001
        if permit._authority is not self._authority:  # noqa: SLF001
            _invalid()
        if reason == "cancelled":
            permit._stop.cancel()  # noqa: SLF001
        return permit._owner_stop(reason)  # noqa: SLF001


@dataclass(frozen=True, repr=False, init=False)
class RequestControl(_Contract):
    """Trusted UI handle bound permanently to exactly one accepted request."""

    owner: OwnerControl
    permit: DispatchPermit
    lease: OwnerLease

    def _validate(self) -> None:
        if (
            type(self.owner) is not OwnerControl
            or type(self.permit) is not DispatchPermit
            or type(self.lease) is not OwnerLease
            or self.permit._authority is not self.owner._authority  # noqa: SLF001
            or self.permit._lease is not self.lease  # noqa: SLF001
        ):
            _invalid()

    def revoke(self) -> None:
        """Revoke only this request's original lease generation."""
        self.owner.revoke(self.lease)

    def stop(self, reason: str = "cancelled") -> StopReceipt:
        """Stop only this request without resolving client identifiers."""
        return self.owner.stop(self.permit, reason)


class LoopOwnedAuthority(_Private):
    """Own original ports and explicit per-request ledgers on one event loop."""

    def __init__(
        self,
        source: AppAuthoritySource | TextAuthoritySource,
        profile: LoopOnlyProfile | NativeProfile,
    ) -> None:
        """Require an explicit profile and the exact loop-bound live source."""
        if type(source) not in {AppAuthoritySource, TextAuthoritySource} or type(
            profile
        ) not in {LoopOnlyProfile, NativeProfile}:
            _invalid()
        self.source, self.profile = source, profile
        self._owner_token = object()
        self._generations: dict[object, int] = {}
        self._leases: dict[int, OwnerLease] = {}
        self._permits: list[DispatchPermit] = []
        self.owner = OwnerControl(self)
        self._on_loop()

    def _on_loop(self) -> None:
        if asyncio.get_running_loop() is not self.source.loop:
            _invalid()

    def _valid(self, lease: OwnerLease) -> bool:
        return (
            type(lease) is OwnerLease
            and self._leases.get(id(lease)) is lease
            and lease.owner is self._owner_token
            and lease.generation == self._generations.get(lease.subject.token, 0)
        )
