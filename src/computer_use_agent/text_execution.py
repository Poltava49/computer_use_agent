# Copyright 2026 Computer Use Agent contributors

"""One-shot approved text replacement, independent verification and safe drain."""

import asyncio
from collections.abc import Coroutine
from dataclasses import dataclass, field
from typing import Never, cast
from uuid import uuid4

from computer_use_agent import Status
from computer_use_agent.text_contracts import (
    PreparedTextPlan,
    TextActionResult,
    TextApplyRequest,
    TextProposal,
)
from computer_use_agent.text_ports import (
    TTL_MS,
    ApprovalRequest,
    Clock,
    LocalApproval,
    TargetProbe,
    TextGrant,
    TextIdentity,
    TextPolicy,
    TextReader,
    TextReading,
    TextTargetChangedError,
    TextTargetInfo,
    TextWriter,
    invalid,
)

_TTL = 10.0
_MACHINE = 5.0
_HUMAN = 300.0


@dataclass(frozen=True)
class TextObservation:
    """A target reference without text, size, hash, title or label."""

    snapshot_id: str = field(repr=False)
    element_id: str = field(repr=False)
    ttl_ms: int
    role: str

    def __post_init__(self) -> None:
        """Validate the closed output using the established UUID contract."""
        TextProposal(self.snapshot_id, self.element_id, "")
        if (
            type(self.ttl_ms) is not int
            or self.ttl_ms != TTL_MS
            or type(self.role) is not str
            or self.role not in {"text_field", "text_area"}
        ):
            invalid()

    def to_dict(self) -> dict[str, object]:
        """Return a fresh content-free DTO."""
        return {
            "snapshot_id": self.snapshot_id,
            "element_id": self.element_id,
            "ttl_ms": self.ttl_ms,
            "role": self.role,
        }


@dataclass(frozen=True, repr=False)
class _Reference:
    observation: TextObservation
    expires: float


@dataclass(frozen=True, repr=False)
class _Plan:
    plan_id: str
    baseline: str
    desired: str
    grant: TextGrant
    expires: float


@dataclass(repr=False)
class _Budget:
    started: float
    approval_started: float | None = None
    approval_finished: float | None = None

    def elapsed(self, now: float) -> float:
        if self.approval_started is None:
            return now - self.started
        if self.approval_finished is None:
            return self.approval_started - self.started
        return (self.approval_started - self.started) + (now - self.approval_finished)

    def remaining(self, now: float) -> float:
        return max(0.0, _MACHINE - self.elapsed(now))


@dataclass(repr=False)
class _Attempt:
    plan: _Plan
    budget: _Budget
    cancelled: asyncio.Event
    stopped: str | None = None
    dispatched: bool = False
    task: asyncio.Task[TextActionResult] | None = None
    signal: asyncio.Task[bool] | None = None


class _StopError(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _stop(reason: str) -> Never:
    raise _StopError(reason) from None


def _result(reason: str, *, dispatched: bool = False) -> TextActionResult:
    if reason in {"confirmed", "already_set"}:
        status = Status.COMPLETED
        effect = "applied" if reason == "confirmed" else "not_sent"
    elif reason == "cancelled":
        status, effect = Status.CANCELLED, "unknown" if dispatched else "not_sent"
    elif dispatched and reason != "rejected":
        status = Status.UNVERIFIED
        effect = "unknown"
        reason = "timeout" if reason in {"budget", "stale", "timeout"} else "mismatch"
    elif reason == "budget":
        status, effect = Status.LIMIT_REACHED, "not_sent"
    else:
        status, effect = (
            Status.FAILED,
            "not_applied" if reason == "rejected" else "not_sent",
        )
    return TextActionResult(status, status is Status.COMPLETED, effect, reason)


def _consumed(signal: asyncio.Task[bool]) -> bool:
    return (
        signal.done()
        and not signal.cancelled()
        and signal.exception() is None
        and signal.result() is True
    )


class TextSession:
    """Bind one retained identity to explicit local approval, never self-approve."""

    def __init__(
        self,
        identity: TextIdentity,
        *,
        probe: TargetProbe,
        reader: TextReader,
        verifier: TextReader,
        writer: TextWriter,
        approval: LocalApproval,
        policy: TextPolicy,
        clock: Clock,
    ) -> None:
        """Keep private capabilities in memory; no native or model operations."""
        if type(identity) is not TextIdentity:
            invalid()
        self._identity = identity
        self._probe, self._reader, self._verifier = probe, reader, verifier
        self._writer, self._approval, self._policy = writer, approval, policy
        self._clock = clock
        self._owner = object()
        self._generation = 0
        self._busy = False
        self._reference: _Reference | None = None
        self._plan: _Plan | None = None
        self._pending: _Attempt | None = None
        self._retiring: asyncio.Task[object] | None = None
        self._tasks: set[asyncio.Task[object]] = set()

    def __repr__(self) -> str:
        """Avoid exposing private references or content in diagnostics."""
        return "TextSession()"

    def _retain[T](self, coroutine: Coroutine[object, object, T]) -> asyncio.Task[T]:
        task = asyncio.create_task(coroutine)
        # Task is invariant; registry only awaits and retrieves opaque results.
        stored = cast("asyncio.Task[object]", task)
        self._tasks.add(stored)
        task.add_done_callback(self._consume)
        return task

    def _consume(self, task: asyncio.Task[object]) -> None:
        if not task.cancelled():
            task.exception()
        self._tasks.discard(task)
        if self._retiring is task:
            self._retiring = None

    def _admit(
        self,
        cancelled: asyncio.Event,
        *,
        pending: bool = False,
        defer_cancel: bool = False,
    ) -> None:
        if cancelled.is_set() and not defer_cancel:
            _stop("cancelled")
        if self._busy:
            _stop("busy")
        if self._pending is not None and not pending:
            _stop("pending_review")
        if (
            self._pending is None
            and self._retiring is not None
            and not self._retiring.done()
        ):
            _stop("busy")
        self._busy = True

    def _guard(
        self,
        budget: _Budget,
        cancelled: asyncio.Event,
        plan: _Plan | None = None,
    ) -> None:
        if cancelled.is_set():
            _stop("cancelled")
        if self._policy.allowed() is not True:
            _stop("denied")
        if plan is not None and self._approval.valid(plan.grant) is not True:
            _stop("denied")
        now = self._clock()
        if budget.elapsed(now) >= _MACHINE:
            _stop("budget")
        if plan is not None and now >= plan.expires:
            _stop("stale")

    def _info(self, info: object) -> TextTargetInfo:
        if type(info) is not TextTargetInfo:
            _stop("unsupported")
        if info.identity is not self._identity:
            _stop("target_changed")
        if not info.usable():
            _stop("unsupported")
        return info

    def _reading(self, reading: object) -> TextReading:
        if type(reading) is not TextReading:
            _stop("unsupported")
        self._info(reading.info)
        return reading

    async def _wait[T](
        self,
        coroutine: Coroutine[object, object, T],
        cancelled: asyncio.Event,
        seconds: float,
        attempt: _Attempt | None = None,
    ) -> T:
        signal = self._retain(cancelled.wait())
        if attempt is not None:
            attempt.signal = signal
        task = self._retain(coroutine)
        if attempt is not None:
            attempt.task = cast("asyncio.Task[TextActionResult]", task)
        try:
            async with asyncio.timeout(max(0.0, seconds)):
                await asyncio.wait({task, signal}, return_when=asyncio.FIRST_COMPLETED)
            if cancelled.is_set() or _consumed(signal):
                _stop("cancelled")
            if not task.done():
                _stop("cancelled")
            return task.result()
        except asyncio.CancelledError:
            reason = "cancelled"
        except Exception as error:  # noqa: BLE001
            # Ports are untrusted; no raw exception crosses the public boundary.
            reason = self._failure(error, cancelled)
        finally:
            signal.cancel()
        # A consumed pulse remains cancellation even if Event.clear and timeout race.
        if _consumed(signal):
            reason = "cancelled"
        if attempt is not None:
            attempt.stopped = reason
        if not task.done():
            self._retiring = cast("asyncio.Task[object]", task)
        _stop(reason)

    @staticmethod
    def _failure(error: Exception, cancelled: asyncio.Event) -> str:
        if cancelled.is_set():
            return "cancelled"
        if isinstance(error, _StopError):
            return error.reason
        if isinstance(error, TimeoutError):
            return "budget"
        if isinstance(error, TextTargetChangedError):
            return "target_changed"
        return "unsupported"

    async def observe(
        self, cancelled: asyncio.Event
    ) -> TextObservation | TextActionResult:
        """Publish fresh references without disclosing any application content."""
        try:
            self._admit(cancelled, pending=True)
        except _StopError as error:
            return _result(error.reason)
        budget = _Budget(self._clock())
        try:
            self._reference, self._plan = None, None
            self._generation += 1
            self._guard(budget, cancelled)
            pending = self._pending
            if pending is not None:
                if pending.task is None or not pending.task.done():
                    _stop("pending_review")
                self._reading(
                    await self._wait(
                        self._verifier.read(self._identity),
                        cancelled,
                        budget.remaining(self._clock()),
                    )
                )
                self._guard(budget, cancelled)
            info = self._info(
                await self._wait(
                    self._probe.inspect(),
                    cancelled,
                    budget.remaining(self._clock()),
                )
            )
            self._guard(budget, cancelled)
            observation = TextObservation(str(uuid4()), str(uuid4()), TTL_MS, info.role)
            self._reference = _Reference(observation, self._clock() + _TTL)
            self._pending = None
        except _StopError as error:
            return _result(error.reason)
        except Exception:  # noqa: BLE001
            return _result("cancelled" if cancelled.is_set() else "unsupported")
        finally:
            self._busy = False
        return observation

    async def _baseline(
        self,
        budget: _Budget,
        cancelled: asyncio.Event,
        grant: TextGrant | None = None,
    ) -> TextReading:
        info = await self._probe.inspect()
        self._guard(budget, cancelled)
        if grant is not None and self._approval.valid(grant) is not True:
            _stop("denied")
        self._info(info)
        reading = await self._reader.read(self._identity)
        self._guard(budget, cancelled)
        if grant is not None and self._approval.valid(grant) is not True:
            _stop("denied")
        return self._reading(reading)

    def _consume_reference(self, proposal: TextProposal) -> None:
        reference = self._reference
        if reference is None or (proposal.snapshot_id, proposal.element_id) != (
            reference.observation.snapshot_id,
            reference.observation.element_id,
        ):
            _stop("stale")
        self._reference = None
        if self._clock() >= reference.expires:
            _stop("stale")

    def _approved(
        self,
        subject: ApprovalRequest,
        grant: object,
        budget: _Budget,
    ) -> TextGrant:
        if budget.approval_started is None or budget.approval_finished is None:
            _stop("denied")
        if budget.approval_finished - budget.approval_started >= _HUMAN:
            _stop("budget")
        if (
            type(grant) is not TextGrant
            or grant.request != subject
            or self._approval.valid(grant) is not True
        ):
            _stop("denied")
        return grant

    async def prepare(
        self,
        proposal: TextProposal,
        cancelled: asyncio.Event,
    ) -> PreparedTextPlan | TextActionResult:
        """Issue one opaque receipt only after exact trusted local approval."""
        if type(proposal) is not TextProposal:
            invalid()
        try:
            self._admit(cancelled)
        except _StopError as error:
            return _result(error.reason)
        budget = _Budget(self._clock())
        try:
            self._consume_reference(proposal)
            self._guard(budget, cancelled)
            baseline = await self._wait(
                self._baseline(budget, cancelled),
                cancelled,
                budget.remaining(self._clock()),
            )
            self._guard(budget, cancelled)
            subject = ApprovalRequest(
                self._identity,
                baseline.text,
                proposal.desired_text,
                object(),
                self._owner,
                self._generation,
            )
            budget.approval_started = self._clock()
            try:
                grant = await self._wait(
                    self._approval.request(subject), cancelled, _HUMAN
                )
            finally:
                budget.approval_finished = self._clock()
            self._guard(budget, cancelled)
            grant = self._approved(subject, grant, budget)
            current = await self._wait(
                self._baseline(budget, cancelled, grant),
                cancelled,
                budget.remaining(self._clock()),
            )
            self._guard(budget, cancelled)
            if self._approval.valid(grant) is not True:
                _stop("denied")
            if current.text != baseline.text:
                _stop("content_changed")
            plan_id = str(uuid4())
            self._plan = _Plan(
                plan_id,
                baseline.text,
                proposal.desired_text,
                grant,
                self._clock() + _TTL,
            )
            return PreparedTextPlan(plan_id, TTL_MS)
        except _StopError as error:
            return _result(error.reason)
        except Exception:  # noqa: BLE001
            return _result("cancelled" if cancelled.is_set() else "unsupported")
        finally:
            self._busy = False

    def _attempt_guard(self, attempt: _Attempt) -> None:
        if attempt.signal is not None and _consumed(attempt.signal):
            attempt.stopped = "cancelled"
        if attempt.stopped is not None:
            _stop(attempt.stopped)
        self._guard(attempt.budget, attempt.cancelled, attempt.plan)

    async def _execute(self, attempt: _Attempt) -> TextActionResult:
        try:
            self._attempt_guard(attempt)
            info = await self._probe.inspect()
            self._attempt_guard(attempt)
            self._info(info)
            current = await self._reader.read(self._identity)
            self._attempt_guard(attempt)
            self._reading(current)
            if current.text != attempt.plan.baseline:
                _stop("content_changed")
            if current.text == attempt.plan.desired:
                check = await self._verifier.read(self._identity)
                self._attempt_guard(attempt)
                self._reading(check)
                if check.text != attempt.plan.baseline:
                    _stop("content_changed")
                return _result("already_set")
            self._attempt_guard(attempt)
            # This synchronous boundary is the actual port entry, not task creation.
            attempt.dispatched = True
            self._pending = attempt
            ack = await self._writer.write(self._identity, attempt.plan.desired)
            self._attempt_guard(attempt)
            if type(ack) is not bool:
                _stop("mismatch")
            if not ack:
                return _result("rejected", dispatched=True)
            check = await self._verifier.read(self._identity)
            self._attempt_guard(attempt)
            self._reading(check)
            if check.text != attempt.plan.desired:
                _stop("mismatch")
            return _result("confirmed", dispatched=True)
        except asyncio.CancelledError:
            return _result("cancelled", dispatched=attempt.dispatched)
        except _StopError as error:
            return _result(error.reason, dispatched=attempt.dispatched)
        except Exception as error:  # noqa: BLE001
            return _result(
                self._failure(error, attempt.cancelled), dispatched=attempt.dispatched
            )

    async def apply(
        self,
        request: TextApplyRequest,
        cancelled: asyncio.Event,
    ) -> TextActionResult:
        """Consume the plan once; retain uncertain writes without retries."""
        if type(request) is not TextApplyRequest:
            invalid()
        try:
            self._admit(cancelled, defer_cancel=True)
        except _StopError as error:
            return _result(error.reason)
        attempt: _Attempt | None = None
        try:
            plan = self._plan
            if plan is None or plan.plan_id != request.plan_id:
                _stop("stale")
            self._plan = None
            budget = _Budget(self._clock())
            self._guard(budget, cancelled, plan)
            attempt = _Attempt(plan, budget, cancelled)
            # _wait retains the task before waiting; _execute guards in its entry.
            coroutine = self._execute(attempt)
            result = await self._wait(
                coroutine, cancelled, budget.remaining(self._clock()), attempt
            )
            self._attempt_guard(attempt)
            if result.effect != "unknown":
                self._pending = None
        except asyncio.CancelledError:
            if attempt is not None:
                attempt.stopped = "cancelled"
            return _result(
                "cancelled", dispatched=attempt is not None and attempt.dispatched
            )
        except _StopError as error:
            return _result(
                error.reason, dispatched=attempt is not None and attempt.dispatched
            )
        except Exception:  # noqa: BLE001
            if attempt is not None:
                attempt.stopped = "unsupported"
            return _result(
                "cancelled" if cancelled.is_set() else "unsupported",
                dispatched=attempt is not None and attempt.dispatched,
            )
        finally:
            self._busy = False
        return result

    async def drain(self) -> None:
        """Owner-only task cleanup; no retry, reconciliation or result rewrite."""
        interrupted = False
        while self._tasks:
            batch = asyncio.gather(*tuple(self._tasks), return_exceptions=True)
            while not batch.done():
                try:
                    await asyncio.shield(batch)
                except asyncio.CancelledError:
                    interrupted = True
        if interrupted:
            raise asyncio.CancelledError
