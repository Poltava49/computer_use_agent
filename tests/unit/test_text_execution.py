# Copyright 2026 Computer Use Agent contributors

from __future__ import annotations

import asyncio
import traceback
from contextlib import suppress
from dataclasses import replace
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest

from computer_use_agent import Status
from computer_use_agent.native_dispatch import (
    DispatchDenied,
    DispatchGrant,
    DispatchPermit,
    LoopOnlyProfile,
    StopUnavailable,
    TextReady,
    TextSubject,
)
from computer_use_agent.text_contracts import (
    TextActionResult,
    TextApplyRequest,
    TextProposal,
)
from computer_use_agent.text_execution import TextObservation, TextSession
from computer_use_agent.text_ports import (
    ApprovalRequest,
    TextGrant,
    TextIdentity,
    TextReading,
    TextTargetInfo,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine

    from computer_use_agent.text_execution import _Attempt

BASELINE_LIMIT = 65536
MACHINE_END = 11
HUMAN_LIMIT = 300
PLAN_TTL_MS = 10000
POSTVERIFY_GUARDS = 2


def run(coroutine: Coroutine[object, object, None]) -> None:
    async def bounded() -> None:
        # Independent wall-clock watchdog; functional deadlines remain unchanged.
        async with asyncio.timeout(10):
            await coroutine

    asyncio.run(bounded())


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Stand:
    def __init__(self) -> None:
        self.clock = Clock()
        self.identity = TextIdentity()
        self.info = TextTargetInfo(
            self.identity,
            "text_field",
            enabled=True,
            writable=True,
            protected=False,
            supported=True,
        )
        self.text = "baseline"
        self.writes = 0
        self.reads = 0
        self.checks = 0
        self.approvals = 0
        self.permitted = True
        self.revoked = False
        self.accept = True
        self.ack: object = True
        self.approval_delay = 0.0
        self.probe_hook: Callable[[], Awaitable[None]] | None = None
        self.read_hook: Callable[[], Awaitable[None]] | None = None
        self.verify_hook: Callable[[], Awaitable[None]] | None = None
        self.write_hook: Callable[[], Awaitable[None]] | None = None
        self.approve_hook: Callable[[ApprovalRequest], TextGrant] | None = None
        self.apply_effect = True
        self.approval_gate: asyncio.Event | None = None
        self.write_gate: asyncio.Event | None = None
        self.entered = asyncio.Event()
        self.approval_entered = asyncio.Event()
        self.session = TextSession(
            self.identity,
            probe=self,
            reader=self,
            verifier=Verifier(self),
            writer=self,
            approval=self,
            policy=self,
            clock=self.clock,
            dispatch_profile=LoopOnlyProfile(),
        )

    def allowed(self) -> bool:
        return self.permitted

    async def inspect(self) -> TextTargetInfo:
        if self.probe_hook:
            await self.probe_hook()
        return self.info

    async def read(self, identity: TextIdentity) -> TextReading:
        self.reads += 1
        if self.read_hook:
            await self.read_hook()
        return TextReading(self.info, self.text)

    async def write(
        self, subject: TextSubject, permit: DispatchPermit
    ) -> bool | DispatchDenied:
        claimed = await permit.claim(
            TextReady(permit.ticket, self.info, TextReading(self.info, self.text))
        )
        if type(claimed) is DispatchDenied:
            return claimed
        desired_text = subject.desired
        self.writes += 1
        self.entered.set()
        if self.write_gate:
            await self.write_gate.wait()
        if self.write_hook:
            await self.write_hook()
        if isinstance(self.ack, Exception):
            raise self.ack
        if self.ack is True and self.apply_effect:
            self.text = desired_text
        return cast("bool", self.ack)

    async def request(self, request: ApprovalRequest) -> TextGrant | None:
        self.approvals += 1
        self.approval_entered.set()
        if self.approval_gate:
            await self.approval_gate.wait()
        self.clock.now += self.approval_delay
        if self.approve_hook:
            return self.approve_hook(request)
        return TextGrant(request) if self.accept else None

    def valid(self, grant: TextGrant) -> bool:
        return not self.revoked

    async def plan(self, desired: str = "desired") -> TextApplyRequest:
        observed = await self.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        prepared = await self.session.prepare(
            TextProposal(observed.snapshot_id, observed.element_id, desired),
            asyncio.Event(),
        )
        assert not isinstance(prepared, TextActionResult)
        return TextApplyRequest(prepared.plan_id)


class Verifier:
    def __init__(self, stand: Stand) -> None:
        self.stand = stand

    async def read(self, identity: TextIdentity) -> TextReading:
        self.stand.checks += 1
        if self.stand.verify_hook:
            await self.stand.verify_hook()
        return TextReading(self.stand.info, self.stand.text)


def test_exact_approved_replacement_and_no_disclosure() -> None:
    async def scenario() -> None:
        stand = Stand()
        desired = " \r\ne\u0301🦊\x00 "
        request = await stand.plan(desired)
        result = await stand.session.apply(request, asyncio.Event())
        assert result.status is Status.COMPLETED
        assert result.reason == "confirmed"
        assert stand.text == desired
        assert stand.writes == 1
        assert stand.checks == 1
        replay = await stand.session.apply(request, asyncio.Event())
        assert replay.reason == "stale"
        await stand.session.drain()

    run(scenario())


def test_changed_baseline_precedes_already_set() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        stand.text = "desired"
        result = await stand.session.apply(request, asyncio.Event())
        assert result.reason == "content_changed"
        assert result.effect == "not_sent"
        assert stand.writes == 0

    run(scenario())


def test_human_six_seconds_is_not_machine_budget() -> None:
    async def scenario() -> None:
        stand = Stand()
        stand.approval_delay = 6
        request = await stand.plan()
        result = await stand.session.apply(request, asyncio.Event())
        assert result.reason == "confirmed"

    run(scenario())


def test_event_cancels_human_wait_without_late_plan() -> None:
    async def scenario() -> None:
        stand = Stand()
        stand.approval_gate = asyncio.Event()
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        cancelled = asyncio.Event()
        task = asyncio.create_task(
            stand.session.prepare(
                TextProposal(observed.snapshot_id, observed.element_id, "desired"),
                cancelled,
            )
        )
        await stand.approval_entered.wait()
        cancelled.set()
        result = await task
        assert isinstance(result, TextActionResult)
        assert result.reason == "cancelled"
        assert result.effect == "not_sent"
        stand.approval_gate.set()
        await stand.session.drain()
        assert stand.writes == 0

    run(scenario())


def configure_action(stand: Stand, case: str) -> None:
    metadata: dict[str, Callable[[TextTargetInfo], TextTargetInfo]] = {
        "target": lambda info: replace(info, identity=TextIdentity()),
        "secure": lambda info: replace(info, protected=True),
        "readonly": lambda info: replace(info, writable=False),
        "disabled": lambda info: replace(info, enabled=False),
        "unsupported": lambda info: replace(info, supported=False),
    }
    if case in metadata:
        stand.info = metadata[case](stand.info)
    elif case == "expired":
        stand.clock.now = 10
    else:
        updates: dict[str, tuple[str, object]] = {
            "denied": ("permitted", False),
            "revoked": ("revoked", True),
            "changed": ("text", "third"),
            "rejected": ("ack", False),
            "invalid_ack": ("ack", 1),
            "false_ack": ("apply_effect", False),
            "exception": ("ack", OSError("private-error-content")),
        }
        name, value = updates[case]
        setattr(stand, name, value)


@pytest.mark.parametrize(
    ("case", "reason", "effect"),
    [
        ("denied", "denied", "not_sent"),
        ("revoked", "denied", "not_sent"),
        ("target", "target_changed", "not_sent"),
        ("secure", "unsupported", "not_sent"),
        ("readonly", "unsupported", "not_sent"),
        ("disabled", "unsupported", "not_sent"),
        ("unsupported", "unsupported", "not_sent"),
        ("expired", "stale", "not_sent"),
        ("changed", "content_changed", "not_sent"),
        ("rejected", "rejected", "not_applied"),
        ("invalid_ack", "mismatch", "unknown"),
        ("false_ack", "mismatch", "unknown"),
        ("exception", "mismatch", "unknown"),
    ],
)
def test_action_outcomes(case: str, reason: str, effect: str) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        configure_action(stand, case)
        result = await stand.session.apply(request, asyncio.Event())
        assert (result.reason, result.effect, result.verified) == (
            reason,
            effect,
            False,
        )
        assert stand.writes == (0 if effect == "not_sent" else 1)
        await stand.session.drain()

    run(scenario())


def test_already_set_requires_independent_read() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan("baseline")
        result = await stand.session.apply(request, asyncio.Event())
        assert result.reason == "already_set"
        assert result.verified is True
        assert stand.checks == 1
        assert stand.writes == 0

    run(scenario())


def test_already_set_verifier_change_is_content_changed() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan("baseline")

        async def edit() -> None:
            stand.text = "third"

        stand.verify_hook = edit
        result = await stand.session.apply(request, asyncio.Event())
        assert result.reason == "content_changed"
        assert stand.writes == 0

    run(scenario())


@pytest.mark.parametrize("seconds", [5.0, 10.0])
def test_post_dispatch_time_expiry_is_unknown(seconds: float) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()

        async def advance() -> None:
            stand.clock.now += seconds

        stand.write_hook = advance
        result = await stand.session.apply(request, asyncio.Event())
        assert (result.reason, result.effect) == ("timeout", "unknown")
        assert stand.writes == 1
        pending = await stand.session.apply(request, asyncio.Event())
        assert pending.reason == "pending_review"
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        assert result.reason == "timeout"

    run(scenario())


@pytest.mark.parametrize("outer_cancel", [False, True])
def test_cancelled_write_stays_pending_and_drain_is_shielded(
    *,
    outer_cancel: bool,
) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        stand.write_gate = asyncio.Event()
        cancelled = asyncio.Event()
        task = asyncio.create_task(stand.session.apply(request, cancelled))
        await stand.entered.wait()
        if outer_cancel:
            task.cancel()
        else:
            cancelled.set()
        result = await task
        assert (result.reason, result.effect) == ("cancelled", "unknown")
        pending = await stand.session.apply(request, asyncio.Event())
        assert pending.reason == "pending_review"
        pending_read = await stand.session.observe(asyncio.Event())
        assert isinstance(pending_read, TextActionResult)
        assert pending_read.reason == "pending_review"
        drain = asyncio.create_task(stand.session.drain())
        await asyncio.sleep(0)
        drain.cancel()
        await asyncio.sleep(0)
        drain.cancel()
        await asyncio.sleep(0)
        assert not drain.done()
        stand.write_gate.set()
        with pytest.raises(asyncio.CancelledError):
            await drain
        assert stand.writes == 1
        assert stand.text == "desired"
        assert result.reason == "cancelled"
        # Drain did not reconcile or authorize another attempt.
        assert (
            await stand.session.apply(request, asyncio.Event())
        ).reason == "pending_review"
        stand.text = "third"
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        assert (await stand.session.apply(request, asyncio.Event())).reason == "stale"
        assert stand.writes == 1

    run(scenario())


@pytest.mark.parametrize(
    "case", ["cancel", "policy", "grant", "ttl", "baseline", "target"]
)
def test_late_worker_entry_rechecks_every_guard(
    case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        stand.clock.now = 9
        gate, entered = asyncio.Event(), asyncio.Event()
        original = stand.session._execute  # noqa: SLF001

        async def delayed(attempt: _Attempt) -> TextActionResult:
            entered.set()
            await gate.wait()
            return await original(attempt)

        monkeypatch.setattr(stand.session, "_execute", delayed)
        task = asyncio.create_task(stand.session.apply(request, asyncio.Event()))
        await entered.wait()
        if case == "cancel":
            task.cancel()
            result = await task
            assert result.reason == "cancelled"
            gate.set()
            await stand.session.drain()
        else:
            if case == "policy":
                stand.permitted = False
            elif case == "grant":
                stand.revoked = True
            elif case == "ttl":
                stand.clock.now = 10
            elif case == "baseline":
                stand.text = "third"
            else:
                stand.info = replace(stand.info, identity=TextIdentity())
            gate.set()
            result = await task
        expected = {
            "cancel": "cancelled",
            "policy": "denied",
            "grant": "denied",
            "ttl": "stale",
            "baseline": "content_changed",
            "target": "target_changed",
        }
        assert result.reason == expected[case]
        assert result.effect == "not_sent"
        assert stand.writes == 0

    run(scenario())


@pytest.mark.parametrize("phase", ["probe", "read", "verify"])
def test_cancellation_after_each_await_never_reports_success(phase: str) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        cancelled = asyncio.Event()

        async def cancel() -> None:
            cancelled.set()

        if phase == "probe":
            stand.probe_hook = cancel
        elif phase == "read":
            stand.read_hook = cancel
        else:
            stand.verify_hook = cancel
        result = await stand.session.apply(request, cancelled)
        assert result.reason == "cancelled"
        assert result.effect == ("unknown" if phase == "verify" else "not_sent")
        assert stand.writes == (1 if phase == "verify" else 0)

    run(scenario())


@pytest.mark.parametrize("size", [4097, 65536, 65537])
def test_private_baseline_bounds_are_independent(size: int) -> None:
    async def scenario() -> None:
        stand = Stand()
        stand.text = "🦊" * size
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        result = await stand.session.prepare(
            TextProposal(observed.snapshot_id, observed.element_id, ""),
            asyncio.Event(),
        )
        if size > BASELINE_LIMIT:
            assert isinstance(result, TextActionResult)
            assert result.reason == "unsupported"
            assert stand.approvals == 0
        else:
            assert not isinstance(result, TextActionResult)
            applied = await stand.session.apply(
                TextApplyRequest(result.plan_id), asyncio.Event()
            )
            assert applied.reason == "confirmed"
            assert stand.text == ""

    run(scenario())


@pytest.mark.parametrize(
    "tamper",
    [
        "equivalent",
        "identity",
        "baseline",
        "desired_text",
        "nonce",
        "owner",
        "generation",
        "ttl_ms",
    ],
)
def test_grant_matches_exact_values_without_wrapper_identity(tamper: str) -> None:
    async def scenario() -> None:
        stand = Stand()

        def decide(subject: ApprovalRequest) -> TextGrant:
            if tamper == "equivalent":
                return TextGrant(replace(subject))
            changes: dict[str, Callable[[ApprovalRequest], ApprovalRequest]] = {
                "identity": lambda item: replace(item, identity=TextIdentity()),
                "baseline": lambda item: replace(item, baseline="changed"),
                "desired_text": lambda item: replace(item, desired_text="other"),
                "nonce": lambda item: replace(item, nonce=object()),
                "owner": lambda item: replace(item, owner=object()),
                "generation": lambda item: replace(item, generation=99),
                "ttl_ms": lambda item: replace(item, ttl_ms=9999),
            }
            return TextGrant(changes[tamper](subject))

        stand.approve_hook = decide
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        result = await stand.session.prepare(
            TextProposal(observed.snapshot_id, observed.element_id, "desired"),
            asyncio.Event(),
        )
        if tamper == "equivalent":
            assert not isinstance(result, TextActionResult)
            assert (
                await stand.session.apply(
                    TextApplyRequest(result.plan_id), asyncio.Event()
                )
            ).reason == "confirmed"
        else:
            assert isinstance(result, TextActionResult)
            assert result.reason == ("unsupported" if tamper == "ttl_ms" else "denied")
            assert stand.writes == 0

    run(scenario())


def test_observed_event_pulse_is_latched_after_clear() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        entered, release = asyncio.Event(), asyncio.Event()
        cancelled = asyncio.Event()

        async def hold() -> None:
            entered.set()
            await release.wait()

        stand.read_hook = hold
        task = asyncio.create_task(stand.session.apply(request, cancelled))
        await entered.wait()
        cancelled.set()
        # Allow the registered waiter to consume the pulse before clearing it.
        await asyncio.sleep(0)
        cancelled.clear()
        release.set()
        result = await task
        assert (result.reason, result.effect) == ("cancelled", "not_sent")
        await stand.session.drain()
        assert stand.writes == 0

    run(scenario())


def test_machine_budget_is_cumulative_across_human_phase() -> None:
    async def scenario() -> None:
        stand = Stand()
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        stand.approval_delay = 6

        async def probe_time() -> None:
            stand.clock.now += 1

        async def read_time() -> None:
            stand.clock.now += 1 if stand.reads == 1 else 2

        stand.probe_hook, stand.read_hook = probe_time, read_time
        result = await stand.session.prepare(
            TextProposal(observed.snapshot_id, observed.element_id, "desired"),
            asyncio.Event(),
        )
        assert isinstance(result, TextActionResult)
        assert result.reason == "budget"
        assert stand.clock.now == MACHINE_END
        assert stand.approvals == 1
        assert stand.writes == 0

    run(scenario())


@pytest.mark.parametrize("human", [299.0, 300.0])
def test_human_deadline_and_plan_ttl_start_after_approval(human: float) -> None:
    async def scenario() -> None:
        stand = Stand()
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        stand.clock.now = 9
        stand.approval_delay = human
        result = await stand.session.prepare(
            TextProposal(observed.snapshot_id, observed.element_id, "desired"),
            asyncio.Event(),
        )
        if human == HUMAN_LIMIT:
            assert isinstance(result, TextActionResult)
            assert result.reason == "budget"
        else:
            assert not isinstance(result, TextActionResult)
            assert result.ttl_ms == PLAN_TTL_MS
            stand.clock.now += 9
            applied = await stand.session.apply(
                TextApplyRequest(result.plan_id), asyncio.Event()
            )
            assert applied.reason == "confirmed"

    run(scenario())


@pytest.mark.parametrize("phase", ["snapshot", "plan"])
def test_ttl_exact_boundary_and_foreign_id_does_not_consume(phase: str) -> None:
    async def scenario() -> None:
        stand = Stand()
        foreign = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        if phase == "snapshot":
            bad = await stand.session.prepare(
                TextProposal(foreign, foreign, "desired"), asyncio.Event()
            )
            assert isinstance(bad, TextActionResult)
            assert bad.reason == "stale"
            stand.clock.now = 10
            expired = await stand.session.prepare(
                TextProposal(observed.snapshot_id, observed.element_id, "desired"),
                asyncio.Event(),
            )
        else:
            prepared = await stand.session.prepare(
                TextProposal(observed.snapshot_id, observed.element_id, "desired"),
                asyncio.Event(),
            )
            assert not isinstance(prepared, TextActionResult)
            assert (
                await stand.session.apply(TextApplyRequest(foreign), asyncio.Event())
            ).reason == "stale"
            stand.clock.now = 10
            expired = await stand.session.apply(
                TextApplyRequest(prepared.plan_id), asyncio.Event()
            )
        assert isinstance(expired, TextActionResult)
        assert expired.reason == "stale"
        assert stand.writes == 0

    run(scenario())


def test_decline_and_baseline_change_during_approval() -> None:
    async def scenario() -> None:
        for decline in (True, False):
            stand = Stand()
            stand.accept = not decline

            def change(subject: ApprovalRequest, target: Stand = stand) -> TextGrant:
                target.text = "desired"
                return TextGrant(subject)

            if not decline:
                stand.approve_hook = change
            observed = await stand.session.observe(asyncio.Event())
            assert isinstance(observed, TextObservation)
            result = await stand.session.prepare(
                TextProposal(observed.snapshot_id, observed.element_id, "desired"),
                asyncio.Event(),
            )
            assert isinstance(result, TextActionResult)
            assert result.reason == ("denied" if decline else "content_changed")
            assert stand.writes == 0

    run(scenario())


def test_busy_is_not_another_write() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        stand.write_gate = asyncio.Event()
        task = asyncio.create_task(stand.session.apply(request, asyncio.Event()))
        await stand.entered.wait()
        result = await stand.session.apply(request, asyncio.Event())
        assert result.reason == "busy"
        assert stand.writes == 1
        stand.write_gate.set()
        assert (await task).reason == "confirmed"

    run(scenario())


def test_observation_is_fresh_and_content_free() -> None:
    async def scenario() -> None:
        stand = Stand()
        first = await stand.session.observe(asyncio.Event())
        second = await stand.session.observe(asyncio.Event())
        assert isinstance(first, TextObservation)
        assert isinstance(second, TextObservation)
        assert first.snapshot_id != second.snapshot_id
        assert first.element_id != second.element_id
        assert set(second.to_dict()) == {"snapshot_id", "element_id", "ttl_ms", "role"}
        public = second.to_dict()
        public.clear()
        assert second.to_dict()["role"] == "text_field"
        assert stand.text not in repr(second)
        assert second.snapshot_id not in repr(second)
        assert stand.reads == 0
        stale = await stand.session.prepare(
            TextProposal(first.snapshot_id, first.element_id, "desired"),
            asyncio.Event(),
        )
        assert isinstance(stale, TextActionResult)
        assert stale.reason == "stale"

    run(scenario())


def test_wrong_typed_public_requests_reject_before_ports() -> None:
    async def scenario() -> None:
        stand = Stand()
        with pytest.raises(ValueError, match=r"^Invalid text execution contract$"):
            await stand.session.prepare(
                cast("TextProposal", {"private": "text"}), asyncio.Event()
            )
        with pytest.raises(ValueError, match=r"^Invalid text execution contract$"):
            await stand.session.apply(
                cast("TextApplyRequest", "private"), asyncio.Event()
            )
        assert (stand.reads, stand.approvals, stand.writes) == (0, 0, 0)

    run(scenario())


@pytest.mark.parametrize("phase", ["observe", "prepare", "apply"])
def test_machine_budget_checked_after_probe(phase: str) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan() if phase == "apply" else None
        observed = (
            await stand.session.observe(asyncio.Event()) if phase == "prepare" else None
        )

        async def expire() -> None:
            stand.clock.now += 5

        stand.probe_hook = expire
        before_reads = stand.reads
        result: object
        if phase == "observe":
            result = await stand.session.observe(asyncio.Event())
        elif phase == "prepare":
            assert isinstance(observed, TextObservation)
            result = await stand.session.prepare(
                TextProposal(observed.snapshot_id, observed.element_id, "desired"),
                asyncio.Event(),
            )
        else:
            assert request is not None
            result = await stand.session.apply(request, asyncio.Event())
        assert isinstance(result, TextActionResult)
        assert (result.reason, result.effect) == ("budget", "not_sent")
        assert stand.reads == before_reads
        assert stand.writes == 0

    run(scenario())


def test_prepare_policy_revocation_after_probe_does_not_read_text() -> None:
    async def scenario() -> None:
        stand = Stand()
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)

        async def revoke() -> None:
            stand.permitted = False

        stand.probe_hook = revoke
        result = await stand.session.prepare(
            TextProposal(observed.snapshot_id, observed.element_id, "desired"),
            asyncio.Event(),
        )
        assert isinstance(result, TextActionResult)
        assert result.reason == "denied"
        assert stand.reads == 0
        assert stand.approvals == 0

    run(scenario())


@pytest.mark.parametrize("ack", [False, True])
def test_observed_write_cancellation_pulse_beats_ack(*, ack: bool) -> None:
    async def scenario() -> None:
        stand = Stand()
        stand.ack = ack
        request = await stand.plan()
        cancelled = asyncio.Event()

        async def pulse() -> None:
            cancelled.set()
            await asyncio.sleep(0)
            cancelled.clear()

        stand.write_hook = pulse
        result = await stand.session.apply(request, cancelled)
        assert (result.reason, result.effect) == ("cancelled", "unknown")
        assert stand.writes == 1
        await stand.session.drain()
        assert (
            await stand.session.apply(request, asyncio.Event())
        ).reason == "pending_review"

    run(scenario())


def test_oversized_verifier_and_failed_reconciliation_preserve_pending() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()

        async def oversized() -> None:
            stand.text = "🦊" * (BASELINE_LIMIT + 1)

        stand.verify_hook = oversized
        result = await stand.session.apply(request, asyncio.Event())
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextActionResult)
        assert observed.reason == "unsupported"
        stand.permitted = False
        denied = await stand.session.observe(asyncio.Event())
        assert isinstance(denied, TextActionResult)
        assert denied.reason == "denied"
        assert (
            await stand.session.apply(request, asyncio.Event())
        ).reason == "pending_review"
        stand.permitted = True
        stand.verify_hook = None
        stand.text = "third"
        assert isinstance(await stand.session.observe(asyncio.Event()), TextObservation)
        assert result.reason == "mismatch"
        assert stand.writes == 1

    run(scenario())


def test_private_diagnostics_are_redacted() -> None:
    identity = TextIdentity()
    info = TextTargetInfo(
        identity,
        "text_field",
        enabled=True,
        writable=True,
        protected=False,
        supported=True,
    )
    marker = "private-marker-content"
    subject = ApprovalRequest(identity, marker, marker, object(), object(), 0)
    for value in (TextReading(info, marker), subject, TextGrant(subject)):
        assert marker not in repr(value)
    malformed = marker + "\ud800"
    with pytest.raises(
        ValueError, match=r"^Invalid text execution contract$"
    ) as captured:
        TextReading(info, malformed)
    assert marker not in "".join(traceback.format_exception(captured.value))


def test_precancelled_matching_plan_is_consumed() -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        cancelled = asyncio.Event()
        cancelled.set()
        result = await stand.session.apply(request, cancelled)
        assert (result.reason, result.effect) == ("cancelled", "not_sent")
        replay = await stand.session.apply(request, asyncio.Event())
        assert replay.reason == "stale"
        assert stand.writes == 0

    run(scenario())


@pytest.mark.parametrize("case", ["policy", "grant", "ttl", "cancel"])
def test_owner_rechecks_guards_after_completed_worker(
    case: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        stand = Stand()
        request = await stand.plan()
        stand.clock.now = 9
        original = stand.session._wait  # noqa: SLF001
        completed, release = asyncio.Event(), asyncio.Event()

        async def hold[T](
            coroutine: Coroutine[object, object, T],
            cancelled: asyncio.Event,
            seconds: float,
            attempt: _Attempt | None = None,
        ) -> T:
            result = await original(coroutine, cancelled, seconds, attempt)
            if attempt is not None:
                completed.set()
                await release.wait()
            return result

        monkeypatch.setattr(stand.session, "_wait", hold)
        task = asyncio.create_task(stand.session.apply(request, asyncio.Event()))
        await completed.wait()
        assert stand.text == "desired"
        if case == "policy":
            stand.permitted = False
        elif case == "grant":
            stand.revoked = True
        elif case == "ttl":
            stand.clock.now = 10
        else:
            task.cancel()
        release.set()
        result = await task
        expected = (
            "cancelled"
            if case == "cancel"
            else "timeout"
            if case == "ttl"
            else "mismatch"
        )
        assert (result.reason, result.effect) == (expected, "unknown")
        assert stand.writes == 1
        assert (
            await stand.session.apply(request, asyncio.Event())
        ).reason == "pending_review"

    run(scenario())


@pytest.mark.parametrize("phase", ["human", "pre_dispatch", "post_dispatch"])
def test_consumed_cancellation_beats_timeout_exception_after_event_clear(
    phase: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        stand = Stand()
        cancelled, entered, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        proposal: TextProposal | None = None
        request: TextApplyRequest | None = None
        if phase == "human":
            observed = await stand.session.observe(asyncio.Event())
            assert isinstance(observed, TextObservation)
            proposal = TextProposal(
                observed.snapshot_id, observed.element_id, "desired"
            )
            stand.approval_gate = release
            entered = stand.approval_entered
        else:
            request = await stand.plan()
            if phase == "post_dispatch":
                stand.write_gate = release
                entered = stand.entered
            else:

                async def hold_read() -> None:
                    entered.set()
                    await release.wait()

                stand.read_hook = hold_read
        original_wait = asyncio.wait

        async def collide(
            tasks: set[asyncio.Task[object]],
            *,
            return_when: str,
        ) -> tuple[set[asyncio.Task[object]], set[asyncio.Task[object]]]:
            completed = await original_wait(tasks, return_when=return_when)
            # Simulate the deadline racing with a successfully consumed pulse.
            if cancelled.is_set():
                cancelled.clear()
                raise TimeoutError
            return completed

        monkeypatch.setattr(asyncio, "wait", collide)

        async def invoke() -> TextActionResult:
            if phase == "human":
                assert proposal is not None
                result = await stand.session.prepare(proposal, cancelled)
                assert isinstance(result, TextActionResult)
                return result
            assert request is not None
            return await stand.session.apply(request, cancelled)

        task = asyncio.create_task(invoke())
        await entered.wait()
        cancelled.set()
        result = await task
        release.set()
        await stand.session.drain()
        assert (result.reason, result.effect) == (
            "cancelled",
            "unknown" if phase == "post_dispatch" else "not_sent",
        )
        assert stand.writes == (1 if phase == "post_dispatch" else 0)

    run(scenario())


def test_claimed_exception_preserves_pending_until_independent_observation() -> None:
    async def case() -> None:
        stand = Stand()
        plan = await stand.plan()
        stand.ack = EOFError("private-marker")
        result = await stand.session.apply(plan, asyncio.Event())
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        await stand.session.drain()
        prepared = await stand.session.prepare(
            TextProposal(str(uuid4()), str(uuid4()), "next"),
            asyncio.Event(),
        )
        assert isinstance(prepared, TextActionResult)
        assert prepared.reason == "pending_review"
        assert stand.writes == 1
        observed = await stand.session.observe(asyncio.Event())
        assert isinstance(observed, TextObservation)
        assert stand.writes == 1

    run(case())


def test_unavailable_text_seal_preserves_unknown_pending(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def case() -> None:
        stand = Stand()
        plan = await stand.plan()

        async def no_claim(subject: TextSubject, permit: DispatchPermit) -> bool:
            return True

        monkeypatch.setattr(stand, "write", no_claim)
        monkeypatch.setattr(
            DispatchPermit, "stop_unclaimed", lambda *_args: StopUnavailable()
        )
        result = await stand.session.apply(plan, asyncio.Event())
        await stand.session.drain()
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        prepared = await stand.session.prepare(
            TextProposal(str(uuid4()), str(uuid4()), "next"), asyncio.Event()
        )
        assert isinstance(prepared, TextActionResult)
        assert prepared.reason == "pending_review"
        assert stand.writes == 0

    run(case())


@pytest.mark.parametrize("action", ["stop", "revoke"])
def test_explicit_owner_stop_after_claim_prevents_text_success(
    monkeypatch: pytest.MonkeyPatch,
    action: str,
) -> None:
    async def case() -> None:
        stand = Stand()
        plan = await stand.plan()

        async def stopped_ack(subject: TextSubject, permit: DispatchPermit) -> bool:
            assert (
                type(
                    await permit.claim(
                        TextReady(
                            permit.ticket,
                            stand.info,
                            TextReading(stand.info, stand.text),
                        )
                    )
                )
                is DispatchGrant
            )
            handle = stand.session.owner_control.current_request()
            assert handle is not None
            if action == "revoke":
                handle.revoke()
            else:
                handle.stop("denied")
            stand.writes += 1
            stand.text = subject.desired
            return True

        monkeypatch.setattr(stand, "write", stopped_ack)
        result = await stand.session.apply(plan, asyncio.Event())
        assert (result.reason, result.effect, result.verified) == (
            "mismatch",
            "unknown",
            False,
        )
        await stand.session.drain()

    run(case())


def _withdraw_text_owner(stand: Stand, action: str) -> None:
    handle = stand.session.owner_control.current_request()
    assert handle is not None
    if action == "revoke":
        handle.revoke()
    else:
        handle.stop("cancelled" if action == "cancel" else "denied")


@pytest.mark.parametrize("source", ["policy", "approval", "clock"])
@pytest.mark.parametrize("action", ["stop", "revoke", "cancel"])
def test_reentrant_text_source_callback_cannot_outlive_terminal_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    action: str,
) -> None:
    async def case() -> None:
        stand = Stand()
        plan = await stand.plan()
        ready, checks = False, 0

        async def verified() -> None:
            nonlocal ready
            ready = True

        def withdraw() -> None:
            nonlocal checks
            if ready:
                checks += 1
                if checks == POSTVERIFY_GUARDS:
                    _withdraw_text_owner(stand, action)

        def policy() -> bool:
            withdraw()
            return True

        def approval(_grant: TextGrant) -> bool:
            withdraw()
            return True

        def clock(_clock: Clock) -> float:
            withdraw()
            return stand.clock.now

        stand.verify_hook = verified
        hooks: dict[str, tuple[object, str, object]] = {
            "policy": (stand, "allowed", policy),
            "approval": (stand, "valid", approval),
            "clock": (Clock, "__call__", clock),
        }
        target, name, callback = hooks[source]
        monkeypatch.setattr(target, name, callback)
        result = await stand.session.apply(plan, asyncio.Event())
        await stand.session.drain()
        assert checks == POSTVERIFY_GUARDS
        assert result.reason == ("cancelled" if action == "cancel" else "mismatch")
        assert result.effect == "unknown"
        assert not result.verified

    run(case())


def test_text_task_cancel_in_final_callback_is_latched_before_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def case() -> None:
        stand = Stand()
        plan = await stand.plan()
        ready, checks = False, 0
        results: list[TextActionResult] = []

        async def verified() -> None:
            nonlocal ready
            ready = True

        def approval(_grant: TextGrant) -> bool:
            nonlocal checks
            if ready:
                checks += 1
                if checks == POSTVERIFY_GUARDS:
                    task = asyncio.current_task()
                    assert task is not None
                    task.cancel()
            return True

        async def invoke() -> None:
            results.append(await stand.session.apply(plan, asyncio.Event()))

        monkeypatch.setattr(stand, "valid", approval)
        stand.verify_hook = verified
        task = asyncio.create_task(invoke())
        with suppress(asyncio.CancelledError):
            await task
        await stand.session.drain()
        assert len(results) == 1
        assert (results[0].reason, results[0].effect) == ("cancelled", "unknown")

    run(case())
