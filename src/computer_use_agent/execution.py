# Copyright 2026 Computer Use Agent contributors

"""One-window execution with explicit permissions and independent verification."""

import asyncio
from dataclasses import dataclass
from typing import Protocol, cast
from uuid import uuid4

from computer_use_agent import Status
from computer_use_agent.contracts import ActionResult, SetCheckedRequest

_TTL = 10.0
_DEADLINE = 5.0


class TargetChangedError(OSError):
    """The retained target identity has been lost; never follow a replacement."""


@dataclass(frozen=True)
class Reading:
    """Private adapter state; identity never crosses the public boundary."""

    identity: str
    checked: bool


class Reader(Protocol):
    """Read the selected target without mutation."""

    async def read(self) -> Reading | None:
        """Return current state or None when unsupported."""
        ...


class Writer(Protocol):
    """Apply one explicit state to the exact selected object."""

    async def write(self, identity: str, *, desired: bool) -> bool:
        """Return False only for a guaranteed rejection without application."""
        ...


class Policy(Protocol):
    """Trusted admission policy, checked independently of client input."""

    def allowed(self) -> bool:
        """Return the live read, write and disclosure permission."""
        ...


class Clock(Protocol):
    """Monotonic injectable clock."""

    def __call__(self) -> float:
        """Return elapsed seconds."""
        ...


def _result(reason: str, *, sent: bool = False) -> ActionResult:
    if reason in {"confirmed", "already_set"}:
        status, effect = Status.COMPLETED, "applied" if sent else "not_sent"
    elif reason == "cancelled":
        status, effect = Status.CANCELLED, "unknown" if sent else "not_sent"
    elif reason in {"timeout", "mismatch"}:
        status, effect = Status.UNVERIFIED, "unknown"
    elif reason == "budget":
        status, effect = Status.LIMIT_REACHED, "not_sent"
    else:
        status, effect = Status.FAILED, "not_applied" if sent else "not_sent"
    return ActionResult(
        status=status, verified=status is Status.COMPLETED, effect=effect, reason=reason
    )


class Session:
    """Serialize mutations and retain uncertain effects until a safe fresh read."""

    def __init__(
        self,
        reader: Reader,
        verifier: Reader,
        writer: Writer,
        policy: Policy,
        clock: Clock,
    ) -> None:
        """Bind independent read and write capabilities to one session."""
        self.reader, self.verifier, self.writer = reader, verifier, writer
        self.policy, self.clock = policy, clock
        self._lock = asyncio.Lock()
        self._reference: tuple[str, str, Reading, float] | None = None
        self._pending: tuple[asyncio.Task[bool], str, bool] | None = None

    @staticmethod
    def request(value: object) -> SetCheckedRequest:
        """Validate the complete request before accessing the desktop."""
        return SetCheckedRequest.from_dict(value)

    async def observe(self) -> dict[str, object]:
        """Return public state and replace every previous reference."""
        try:
            async with asyncio.timeout(_DEADLINE):
                async with self._lock:
                    return await self._observe()
        except TimeoutError:
            self._reference = None
            return {"reason": "timeout"}

    async def _observe(self) -> dict[str, object]:
        self._reference = None
        if not self.policy.allowed():
            return {"reason": "denied"}
        try:
            reading = await self.reader.read()
            if self._pending and self._pending[0].done():
                _, identity, _desired = self._pending
                check = await self.verifier.read()
                if check and check.identity == identity and type(check.checked) is bool:
                    self._pending = None
        except TargetChangedError:
            return {"reason": "target_changed"}
        except OSError:
            return {"reason": "unsupported"}
        if not self.policy.allowed():
            return {"reason": "denied"}
        if reading is None or type(reading.checked) is not bool:
            return {"reason": "unsupported"}
        snapshot_id, element_id = str(uuid4()), str(uuid4())
        self._reference = (snapshot_id, element_id, reading, self.clock() + _TTL)
        return {
            "snapshot_id": snapshot_id,
            "element_id": element_id,
            "role": "checkbox",
            "checked": reading.checked,
        }

    async def set_checked(
        self, request: SetCheckedRequest, cancelled: asyncio.Event
    ) -> ActionResult:
        """Consume one reference and execute at most one write attempt."""
        if self._lock.locked():
            return _result("busy")
        async with self._lock:
            return await self._set(request, cancelled)

    def _guard(self, cancelled: asyncio.Event, deadline: float) -> str | None:
        if not self.policy.allowed():
            return "denied"
        if cancelled.is_set():
            return "cancelled"
        if self.clock() >= deadline:
            return "budget"
        return None

    def _before(
        self,
        reference: tuple[str, str, Reading, float] | None,
        request: SetCheckedRequest,
        cancelled: asyncio.Event,
        deadline: float,
    ) -> str | None:
        if (
            reference is None
            or (request.snapshot_id, request.element_id) != reference[:2]
            or self.clock() >= reference[3]
        ):
            return "stale"
        if self._pending:
            return "pending_review"
        return self._guard(cancelled, deadline)

    def _ready(
        self,
        current: Reading | None,
        previous: Reading,
        request: SetCheckedRequest,
        cancelled: asyncio.Event,
        deadline: float,
    ) -> str | None:
        reason = self._guard(cancelled, deadline)
        if reason:
            return reason
        if current is None or type(current.checked) is not bool:
            return "unsupported"
        if current.identity != previous.identity:
            return "target_changed"
        if current.checked is request.desired:
            return "already_set"
        return None

    async def _set(
        self, request: SetCheckedRequest, cancelled: asyncio.Event
    ) -> ActionResult:
        deadline = self.clock() + _DEADLINE
        old_pending = self._pending
        if not self.policy.allowed():
            self._reference = None
            return _result("denied")
        reference, self._reference = self._reference, None
        reason = self._before(reference, request, cancelled, deadline)
        if reason:
            return _result(reason)
        selected = cast("tuple[str, str, Reading, float]", reference)

        try:
            async with asyncio.timeout(_DEADLINE):
                return await self._execute(selected[2], request, cancelled, deadline)
        except asyncio.CancelledError:
            return _result(
                "cancelled",
                sent=self._pending is not None and self._pending is not old_pending,
            )
        except TimeoutError:
            reason = "timeout" if self._pending else "budget"
            if (
                cancelled.is_set()
                and self._pending is not None
                and self._pending is not old_pending
            ):
                reason = "cancelled"
            return _result(reason, sent=reason == "cancelled")
        except OSError as error:
            before_send = (
                "target_changed"
                if isinstance(error, TargetChangedError)
                else "unsupported"
            )
            reason = "mismatch" if self._pending else before_send
            if (
                cancelled.is_set()
                and self._pending is not None
                and self._pending is not old_pending
            ):
                reason = "cancelled"
            return _result(reason, sent=reason == "cancelled")

    async def _execute(
        self,
        previous: Reading,
        request: SetCheckedRequest,
        cancelled: asyncio.Event,
        deadline: float,
    ) -> ActionResult:
        current = await self.reader.read()
        reason = self._ready(current, previous, request, cancelled, deadline)
        if reason:
            return _result(reason)
        if current is None:
            return _result("unsupported")
        task = asyncio.create_task(
            self.writer.write(current.identity, desired=request.desired)
        )
        self._pending = (task, current.identity, request.desired)
        task.add_done_callback(_consume)
        return await self._after_send(
            task,
            current.identity,
            desired=request.desired,
            cancelled=cancelled,
            deadline=deadline,
        )

    def _acknowledge(self, task: asyncio.Task[bool]) -> ActionResult | None:
        value = task.result()
        if type(value) is not bool:
            return _result("mismatch")
        if not value:
            self._pending = None
            return _result("rejected", sent=True)
        return None

    async def _after_send(
        self,
        task: asyncio.Task[bool],
        identity: str,
        *,
        desired: bool,
        cancelled: asyncio.Event,
        deadline: float,
    ) -> ActionResult:
        cancel_task = asyncio.create_task(cancelled.wait())
        try:
            await asyncio.wait({task, cancel_task}, return_when=asyncio.FIRST_COMPLETED)
            reason = "cancelled" if cancelled.is_set() else None
            if not self.policy.allowed() and reason is None:
                reason = "mismatch"
            if reason:
                return _result(reason, sent=True)
            result = self._acknowledge(task)
            if result:
                return result
            check = await self.verifier.read()
            if cancelled.is_set():
                return _result("cancelled", sent=True)
            if self.clock() >= deadline:
                return _result("timeout")
            if (
                not self.policy.allowed()
                or check is None
                or check.identity != identity
                or check.checked is not desired
            ):
                return _result("mismatch")
            self._pending = None
            return _result("confirmed", sent=True)
        finally:
            cancel_task.cancel()
            cancel_task.add_done_callback(_consume)


def _consume(task: asyncio.Task[bool]) -> None:
    """Retrieve late exceptions without changing the published terminal result."""
    if not task.cancelled():
        task.exception()
