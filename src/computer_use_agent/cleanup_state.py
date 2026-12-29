# Copyright 2026 Computer Use Agent contributors
"""Track explicit owned cleanup receipts without changing cancellation."""

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

Outcome = Literal["active", "success", "failed", "unknown"]


class CleanupError(Exception):
    """Indicate failed or unconfirmed owned cleanup after SIGTERM."""


@dataclass
class _Receipt:
    outcome: Outcome = "active"
    children: list["_Receipt"] = field(default_factory=list)

    def status(self) -> Outcome:
        statuses = [self.outcome, *(child.status() for child in self.children)]
        if "failed" in statuses:
            return "failed"
        if "unknown" in statuses:
            return "unknown"
        if "active" in statuses:
            return "active"
        return "success"

    def finish(self, *, cancelled: bool = False) -> None:
        if self.outcome in {"failed", "unknown"}:
            return
        statuses = [child.status() for child in self.children]
        if "failed" in statuses:
            self.outcome = "failed"
        elif any(value != "success" for value in statuses) or (
            cancelled and not statuses
        ):
            self.outcome = "unknown"
        else:
            self.outcome = "success"


@dataclass
class CleanupLedger:
    """Keep receipts for exactly one supervisor and its inherited contexts."""

    roots: list[_Receipt] = field(default_factory=list)

    def status(self) -> Outcome:
        """Require every registered boundary, retaining failure priority."""
        statuses = [receipt.status() for receipt in self.roots]
        if "failed" in statuses:
            return "failed"
        if not statuses or any(value != "success" for value in statuses):
            return "unknown"
        return "success"

    def require_shutdown(self) -> None:
        """Reject recorded failures even when a worker masked its exception."""
        if self.roots and self.status() != "success":
            raise CleanupError from None


_LEDGER: ContextVar[CleanupLedger | None] = ContextVar("cleanup_ledger", default=None)
_PHASE: ContextVar[_Receipt | None] = ContextVar("cleanup_phase", default=None)


@contextmanager
def cleanup_tracking() -> Iterator[CleanupLedger]:
    """Isolate nested supervisors, restoring their caller's cleanup phase."""
    ledger = CleanupLedger()
    ledger_token = _LEDGER.set(ledger)
    phase_token = _PHASE.set(None)
    try:
        yield ledger
    finally:
        _PHASE.reset(phase_token)
        _LEDGER.reset(ledger_token)


@contextmanager
def cleanup_scope(*, incoming: BaseException | None = None) -> Iterator[None]:
    """Observe an entire owned finalizer, with a narrow SDK passthrough exemption."""
    ledger = _LEDGER.get()
    if ledger is None:
        yield
        return
    receipt = _Receipt()
    parent = _PHASE.get()
    (parent.children if parent is not None else ledger.roots).append(receipt)
    token = _PHASE.set(receipt)
    try:
        yield
    except asyncio.CancelledError:
        receipt.finish(cancelled=True)
        raise
    except Exception as error:
        if incoming is not None and error is incoming:
            receipt.finish()
        else:
            receipt.outcome = "failed"
        raise
    else:
        receipt.finish()
    finally:
        if receipt.outcome == "active":
            receipt.outcome = "unknown"
        _PHASE.reset(token)


class CleanupStep:
    """Retain a completion receipt only in its original cleanup phase."""

    def __init__(self) -> None:
        """Register before existing work; remain inert outside owned cleanup."""
        self._scope = _PHASE.get() if _LEDGER.get() is not None else None
        self._receipt = _Receipt()
        if self._scope is not None:
            self._scope.children.append(self._receipt)

    def complete(self) -> None:
        """Confirm actual completion without clearing a prior failure."""
        if self._scope is _PHASE.get() and self._receipt.outcome == "active":
            self._receipt.outcome = "success"

    def fail(self) -> None:
        """Latch a cleanup error before an existing adapter masks it."""
        if self._scope is not None and self._scope is _PHASE.get():
            self._receipt.outcome = "failed"


def cleanup_step() -> CleanupStep:
    """Register one bounded, internal owned cleanup operation."""
    return CleanupStep()
