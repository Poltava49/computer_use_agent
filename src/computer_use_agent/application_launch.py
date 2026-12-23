# Copyright 2026 Computer Use Agent contributors

"""One-shot application launch with retained workers and independent verification."""

import asyncio
from dataclasses import dataclass
from typing import Protocol, cast
from uuid import uuid4

from computer_use_agent import Status
from computer_use_agent.application_launch_contracts import (
    LaunchOffer,
    LaunchRequest,
    LaunchResult,
)
from computer_use_agent.native_dispatch import (
    AppAuthoritySource,
    AppSubject,
    DispatchDenied,
    DispatchPermit,
    LoopOnlyProfile,
    LoopOwnedAuthority,
    NativeProfile,
    OwnerControl,
    StopReceipt,
    StopSource,
)

_TTL = 10.0
_BUDGET = 5.0
_ERROR = "Invalid launch state"


class _Private:
    __slots__ = ()

    def __repr__(self) -> str:
        return "<private launch state>"


class AssetIdentity(_Private):
    """Retain an opaque selected asset identity, never an address or path."""

    __slots__ = ()


class InstanceIdentity(_Private):
    """Retain one opaque running-instance identity, never a PID."""

    __slots__ = ()


class LaunchTargetChangedError(OSError):
    """Indicate loss of the retained identity without exposing adapter input."""

    def __str__(self) -> str:
        """Return a fixed diagnostic."""
        return "target_changed"

    def __repr__(self) -> str:
        """Return a fixed representation."""
        return "LaunchTargetChangedError()"


def _asset(value: AssetIdentity) -> None:
    if type(value) is not AssetIdentity:
        raise ValueError(_ERROR)


def _instance(value: InstanceIdentity) -> None:
    if type(value) is not InstanceIdentity:
        raise ValueError(_ERROR)


def _flags(*, finished: bool, terminated: bool) -> None:
    if type(finished) is not bool or type(terminated) is not bool:
        raise ValueError(_ERROR)


@dataclass(frozen=True, repr=False)
class SelectedApplication(_Private):
    """Bind one trusted local asset to the session."""

    asset: AssetIdentity

    def __post_init__(self) -> None:
        """Reject non-opaque identities."""
        _asset(self.asset)


@dataclass(frozen=True, repr=False)
class ApplicationReading(_Private):
    """Read an asset and at most one unambiguous currently running candidate."""

    asset: AssetIdentity
    instance: InstanceIdentity | None
    finished_launching: bool = False
    terminated: bool = False

    def __post_init__(self) -> None:
        """Validate state without treating unavailable data as absence."""
        _asset(self.asset)
        _flags(finished=self.finished_launching, terminated=self.terminated)
        if self.instance is not None:
            _instance(self.instance)
        elif self.finished_launching or self.terminated:
            raise ValueError(_ERROR)


@dataclass(frozen=True, repr=False)
class InstanceReading(_Private):
    """Represent fresh independent state for an exact retained instance."""

    asset: AssetIdentity
    instance: InstanceIdentity
    finished_launching: bool
    terminated: bool

    def __post_init__(self) -> None:
        """Reject coercion and substituted identity types."""
        _asset(self.asset)
        _instance(self.instance)
        _flags(finished=self.finished_launching, terminated=self.terminated)


@dataclass(frozen=True, repr=False)
class LaunchAccepted(_Private):
    """Carry an instance hint; never evidence that launching is verified."""

    instance_hint: InstanceIdentity

    def __post_init__(self) -> None:
        """Require an opaque instance hint."""
        _instance(self.instance_hint)


@dataclass(frozen=True, repr=False)
class LaunchRejected(_Private):
    """Certify rejection without any effect, unlike a generic callback error."""


class ApplicationReader(Protocol):
    """Read the selected asset afresh without following replacements."""

    async def inspect(self, asset: AssetIdentity) -> ApplicationReading | None:
        """Return one candidate or unavailable/ambiguous state as None."""
        ...


class InstanceVerifier(Protocol):
    """Read exact instance state independently of the launcher acknowledgement."""

    async def read(
        self, asset: AssetIdentity, instance: InstanceIdentity
    ) -> InstanceReading | None:
        """Return fresh state without launching or mutation."""
        ...


class ApplicationLauncher(Protocol):
    """Attempt once after revalidating retained identity at OS dispatch."""

    async def launch(
        self, subject: AppSubject, permit: DispatchPermit
    ) -> LaunchAccepted | LaunchRejected | DispatchDenied:
        """Return an advisory hint or guaranteed rejection, never verification."""
        ...


class LaunchPolicy(Protocol):
    """Read trusted current permission synchronously."""

    def allowed(self) -> bool:
        """Return explicit permission without yielding."""
        ...


class LaunchClock(Protocol):
    """Provide monotonic time independently of client input."""

    def __call__(self) -> float:
        """Return elapsed seconds."""
        ...


@dataclass(repr=False)
class _Operation(_Private):
    expires: float
    deadline: float
    cancelled: asyncio.Event
    uncertain: bool = False
    permit: DispatchPermit | None = None
    stop: StopSource | None = None

    @property
    def possible_dispatch(self) -> bool:
        """Use the committed ledger, never adapter entry, as dispatch truth."""
        return self.uncertain or (self.permit is not None and self.permit.claimed)

    stop_reason: str | None = None
    hint: InstanceIdentity | None = None
    terminal: LaunchResult | None = None
    worker: asyncio.Task[LaunchResult] | None = None


def _result(reason: str, *, sent: bool = False) -> LaunchResult:
    if reason == "launch_confirmed":
        status, effect = Status.COMPLETED, "applied"
    elif reason == "already_running":
        status, effect = Status.COMPLETED, "not_sent"
    elif reason == "cancelled":
        status, effect = Status.CANCELLED, "unknown" if sent else "not_sent"
    elif reason in {"timeout", "mismatch"}:
        status, effect = Status.UNVERIFIED, "unknown"
    elif reason == "budget":
        status, effect = Status.LIMIT_REACHED, "not_sent"
    else:
        status = Status.FAILED
        effect = "not_applied" if reason == "rejected" else "not_sent"
    return LaunchResult(
        status=status, verified=status is Status.COMPLETED, effect=effect, reason=reason
    )


def _consume(task: asyncio.Task[object]) -> None:
    if not task.cancelled():
        task.exception()


class LaunchSession(_Private):
    """Own one asset and preserve uncertain effects until explicit safe review."""

    def __init__(
        self,
        selection: SelectedApplication,
        reader: ApplicationReader,
        verifier: InstanceVerifier,
        launcher: ApplicationLauncher,
        *,
        policy: LaunchPolicy,
        clock: LaunchClock,
        dispatch_profile: LoopOnlyProfile | NativeProfile,
    ) -> None:
        """Bind trusted opaque selection and separate read/write ports."""
        if type(selection) is not SelectedApplication:
            raise ValueError(_ERROR)
        self._asset = selection.asset
        self._reader, self._verifier, self._launcher = reader, verifier, launcher
        self._policy, self._clock = policy, clock
        self._dispatch_profile = dispatch_profile
        self._dispatch_authority: LoopOwnedAuthority | None = None
        self._offer: tuple[str, float] | None = None
        self._active: _Operation | None = None
        self._pending: _Operation | None = None
        self._serving = False
        self._workers: set[asyncio.Task[LaunchResult]] = set()

    @property
    def owner_control(self) -> OwnerControl:
        """Expose an explicit trusted owner handle after an accepted request."""
        if self._dispatch_authority is None:
            raise ValueError(_ERROR)
        return self._dispatch_authority.owner

    @staticmethod
    def _seal(operation: _Operation, reason: str) -> None:
        if operation.stop is not None and reason == "cancelled":
            operation.stop.cancel()
        if operation.permit is not None:
            safe = (
                reason
                if reason
                in {
                    "cancelled",
                    "denied",
                    "budget",
                    "stale",
                    "target_changed",
                    "unsupported",
                }
                else "unsupported"
            )
            receipt = operation.permit.stop_unclaimed(safe)
            if type(
                receipt
            ) is not StopReceipt or not operation.permit.authenticates_stop(receipt):
                operation.uncertain = True

    def _allowed(self) -> bool:
        try:
            return self._policy.allowed() is True
        # A foreign policy failure must never disclose its exception or grant access.
        except Exception:  # noqa: BLE001
            return False

    def _busy(self) -> bool:
        active = self._active
        return self._serving or (
            self._pending is None
            and active is not None
            and active.worker is not None
            and not active.worker.done()
        )

    def prepare(self) -> LaunchOffer | LaunchResult:
        """Replace the offer without exposing the selected local asset."""
        if self._busy():
            return _result("busy")
        if not self._allowed():
            self._offer = None
            return _result("denied")
        if self._pending is not None:
            return _result("pending_review")
        launch_id = str(uuid4())
        self._offer = (launch_id, self._clock() + _TTL)
        return LaunchOffer(launch_id, 10000)

    def _guard(self, operation: _Operation) -> str | None:
        local = self._local_guard(operation)
        if local is not None:
            return local
        try:
            source = self._source_guard(operation)
        except Exception:  # noqa: BLE001
            source = "mismatch" if operation.possible_dispatch else "unsupported"
        # Foreign callbacks may re-enter owner controls or request task cancel.
        # Nothing foreign runs after this authoritative owner-loop snapshot.
        return self._local_guard(operation) or source

    @staticmethod
    def _local_guard(operation: _Operation) -> str | None:
        if (
            operation.cancelled.is_set()
            or operation.stop_reason == "cancelled"
            or (operation.stop is not None and operation.stop.cancelled())
        ):
            return "cancelled"
        return operation.stop_reason or LaunchSession._owner_guard(operation)

    def _source_guard(self, operation: _Operation) -> str | None:
        if not self._allowed():
            return "mismatch" if operation.possible_dispatch else "denied"
        now = self._clock()
        if now >= operation.deadline:
            return "timeout" if operation.possible_dispatch else "budget"
        if not operation.possible_dispatch and now >= operation.expires:
            return "stale"
        return None

    @staticmethod
    def _owner_guard(operation: _Operation) -> str | None:
        reason = (
            operation.permit.owner_stop_reason if operation.permit is not None else None
        )
        if reason is None or reason == "cancelled" or not operation.possible_dispatch:
            return reason
        return "timeout" if reason in {"budget", "stale"} else "mismatch"

    def _guarded(self, operation: _Operation) -> LaunchResult | None:
        reason = self._guard(operation)
        return _result(reason, sent=operation.possible_dispatch) if reason else None

    def _reading_reason(self, reading: ApplicationReading | None) -> str | None:
        if type(reading) is not ApplicationReading:
            return "unsupported"
        if reading.asset is not self._asset:
            return "target_changed"
        if reading.instance is not None and (
            not reading.finished_launching or reading.terminated
        ):
            return "unsupported"
        return None

    def _matches(
        self, reading: InstanceReading | None, instance: InstanceIdentity
    ) -> bool:
        return (
            type(reading) is InstanceReading
            and reading.asset is self._asset
            and reading.instance is instance
        )

    async def _already_running(
        self, operation: _Operation, instance: InstanceIdentity
    ) -> LaunchResult:
        reading = await self._verifier.read(self._asset, instance)
        guarded = self._guarded(operation)
        if guarded:
            return guarded
        if type(reading) is not InstanceReading:
            return _result("unsupported")
        if not self._matches(reading, instance):
            return _result("target_changed")
        if not reading.finished_launching or reading.terminated:
            return _result("unsupported")
        return _result("already_running")

    async def _run(self, operation: _Operation) -> LaunchResult:
        try:
            result = await self._run_guarded(operation)
            if result.effect == "not_sent":
                self._seal(operation, result.reason)
                if operation.possible_dispatch:
                    return _result(
                        "cancelled" if result.reason == "cancelled" else "mismatch",
                        sent=True,
                    )
            return result
        finally:
            if operation.stop is not None:
                await operation.stop.close()

    async def _run_guarded(self, operation: _Operation) -> LaunchResult:
        try:
            return await self._execute(operation)
        except asyncio.CancelledError:
            self._seal(operation, "cancelled")
            operation.stop_reason = "cancelled"
            return _result("cancelled", sent=operation.possible_dispatch)
        # Adapter exceptions are untrusted; map them to finite, safe outcomes.
        except Exception as error:  # noqa: BLE001
            guarded = self._guarded(operation)
            if guarded:
                return guarded
            if operation.possible_dispatch:
                return _result("mismatch")
            return _result(
                "target_changed"
                if isinstance(error, LaunchTargetChangedError)
                else "unsupported"
            )

    async def _inspect(
        self, operation: _Operation
    ) -> ApplicationReading | LaunchResult:
        reading = await self._reader.inspect(self._asset)
        guarded = self._guarded(operation)
        if guarded:
            return guarded
        reason = self._reading_reason(reading)
        if reason:
            return _result(reason)
        return cast("ApplicationReading", reading)

    async def _execute(self, operation: _Operation) -> LaunchResult:
        guarded = self._guarded(operation)
        if guarded:
            return guarded
        reading = await self._inspect(operation)
        if isinstance(reading, LaunchResult):
            return reading
        if reading.instance is not None:
            return await self._already_running(operation, reading.instance)
        return await self._dispatch(operation)

    async def _dispatch(self, operation: _Operation) -> LaunchResult:
        # Task creation is only a reservation; this last read closes its queue gap.
        reading = await self._inspect(operation)
        if isinstance(reading, LaunchResult):
            return reading
        if reading.instance is not None:
            return _result("target_changed")
        permit = operation.permit
        if permit is None or type(permit.subject) is not AppSubject:
            raise ValueError(_ERROR)
        acknowledgement = await self._launcher.launch(permit.subject, permit)
        if type(acknowledgement) is DispatchDenied and permit.accepts_denial(
            acknowledgement
        ):
            guarded = self._guarded(operation)
            return guarded or _result(acknowledgement.reason)
        if not permit.claimed:
            self._seal(operation, "unsupported")
            if operation.possible_dispatch:
                return _result("mismatch")
            return self._guarded(operation) or _result("unsupported")
        return await self._acknowledged(operation, acknowledgement)

    async def _acknowledged(
        self,
        operation: _Operation,
        acknowledgement: LaunchAccepted | LaunchRejected | DispatchDenied,
    ) -> LaunchResult:
        if type(acknowledgement) is LaunchAccepted:
            operation.hint = acknowledgement.instance_hint
        guarded = self._guarded(operation)
        if guarded:
            return guarded
        if type(acknowledgement) is LaunchRejected:
            return _result("rejected", sent=True)
        if type(acknowledgement) is not LaunchAccepted:
            return _result("mismatch")
        return await self._verified(operation, acknowledgement.instance_hint)

    async def _verified(
        self, operation: _Operation, instance: InstanceIdentity
    ) -> LaunchResult:
        reading = await self._verifier.read(self._asset, instance)
        guarded = self._guarded(operation)
        if guarded:
            return guarded
        if (
            not self._matches(reading, instance)
            or reading is None
            or not reading.finished_launching
            or reading.terminated
        ):
            return _result("mismatch")
        return _result("launch_confirmed", sent=True)

    def _worker_done(self, task: asyncio.Task[LaunchResult]) -> None:
        self._workers.discard(task)
        _consume(task)

    @staticmethod
    async def _watch_cancel(operation: _Operation) -> bool:
        await operation.cancelled.wait()
        if operation.terminal is None:
            operation.stop_reason = "cancelled"
        return True

    def _admit(
        self, request: LaunchRequest, cancelled: asyncio.Event, deadline: float
    ) -> _Operation | LaunchResult:
        if self._busy():
            return _result("busy")
        if not self._allowed():
            self._offer = None
            return _result("denied")
        if self._pending is not None:
            return _result("pending_review")
        offer = self._offer
        if offer is None or request.launch_id != offer[0]:
            return _result("stale")
        if self._clock() >= offer[1]:
            self._offer = None
            return _result("stale")
        self._offer = None
        return _Operation(offer[1], deadline, cancelled)

    async def _wait(
        self, operation: _Operation, worker: asyncio.Task[LaunchResult]
    ) -> LaunchResult:
        cancel_waiter = asyncio.create_task(self._watch_cancel(operation))
        try:
            async with asyncio.timeout(max(0.0, operation.deadline - self._clock())):
                await asyncio.wait(
                    {worker, cancel_waiter}, return_when=asyncio.FIRST_COMPLETED
                )
                guarded = self._guarded(operation)
                return guarded or worker.result()
        except asyncio.CancelledError:
            self._seal(operation, "cancelled")
            return _result("cancelled", sent=operation.possible_dispatch)
        except TimeoutError:
            reason = (
                "cancelled"
                if operation.cancelled.is_set()
                else ("timeout" if operation.possible_dispatch else "budget")
            )
            self._seal(operation, reason)
            return _result(reason, sent=operation.possible_dispatch)
        finally:
            cancel_waiter.cancel()
            cancel_waiter.add_done_callback(_consume)

    async def launch(
        self, request: LaunchRequest, cancelled: asyncio.Event
    ) -> LaunchResult:
        """Consume one offer and attempt at most once without replaying unknowns."""
        if type(request) is not LaunchRequest:
            raise ValueError(_ERROR)
        admission = self._admit(request, cancelled, self._clock() + _BUDGET)
        if isinstance(admission, LaunchResult):
            return admission
        operation = admission
        authority = LoopOwnedAuthority(
            AppAuthoritySource(asyncio.get_running_loop(), self._policy, self._clock),
            self._dispatch_profile,
        )
        self._dispatch_authority = authority
        subject = AppSubject(self._asset, object())
        operation.stop = StopSource(cancelled)
        operation.permit = authority.owner.mint_permit(
            subject,
            authority.owner.mint_app_lease(subject),
            operation.deadline,
            operation.expires,
            operation.stop,
        )
        self._serving = True
        self._active = operation
        worker = asyncio.create_task(self._run(operation))
        operation.worker = worker
        self._workers.add(worker)
        worker.add_done_callback(self._worker_done)
        try:
            result = await self._wait(operation, worker)
            # No source callbacks run between this owner snapshot and commit.
            local = self._local_guard(operation)
            if local is not None:
                result = _result(local, sent=operation.possible_dispatch)
            self._seal(operation, result.reason)
            local = self._local_guard(operation)
            if local is not None:
                result = _result(local, sent=operation.possible_dispatch)
            if operation.uncertain and result.effect == "not_sent":
                result = _result(
                    "cancelled" if result.reason == "cancelled" else "mismatch",
                    sent=True,
                )
            operation.terminal = result
            if not worker.done():
                operation.stop_reason = result.reason
            if result.effect == "unknown":
                self._pending = operation
            return result
        finally:
            self._serving = False

    async def reconcile(self, cancelled: asyncio.Event) -> bool:
        """Clear a completed pending operation only through exact independent read."""
        if self._busy():
            return False
        pending = self._pending
        if pending is None:
            return True
        if (
            pending.worker is None
            or not pending.worker.done()
            or pending.hint is None
            or not self._allowed()
            or cancelled.is_set()
        ):
            return False
        deadline = self._clock() + _BUDGET
        self._serving = True
        try:
            async with asyncio.timeout(_BUDGET):
                reading = await self._verifier.read(self._asset, pending.hint)
            if (
                cancelled.is_set()
                or not self._allowed()
                or self._clock() >= deadline
                or not self._matches(reading, pending.hint)
                or reading is None
                or not (reading.terminated or reading.finished_launching)
            ):
                return False
        # Foreign verifier failures cannot disclose raw exception details.
        except (Exception, asyncio.CancelledError):  # noqa: BLE001
            return False
        else:
            self._pending = None
            return True
        finally:
            self._serving = False

    async def drain(self) -> None:
        """Retain every worker through owner cancellation without changing results."""
        cancelled = False
        while self._workers:
            for task in tuple(self._workers):
                if task.done():
                    self._worker_done(task)
            if not self._workers:
                break
            waiting = asyncio.gather(*self._workers, return_exceptions=True)
            while not waiting.done():
                try:
                    await asyncio.shield(waiting)
                except asyncio.CancelledError:
                    cancelled = True
            waiting.result()
        if cancelled:
            raise asyncio.CancelledError
