# Copyright 2026 Computer Use Agent contributors

from __future__ import annotations

import asyncio
import math
import threading
from dataclasses import replace
from typing import TYPE_CHECKING, cast

import pytest

from computer_use_agent.application_launch import (
    ApplicationReading,
    AssetIdentity,
    InstanceIdentity,
)
from computer_use_agent.native_dispatch import (
    AppAuthoritySource,
    AppReady,
    AppSubject,
    DispatchDenied,
    DispatchGrant,
    DispatchTicket,
    DomainUnavailable,
    LoopOnlyProfile,
    LoopOwnedAuthority,
    NativeDeadlines,
    NativeInstant,
    NativeProfile,
    NativeStatus,
    OwnerLease,
    ReadStateUnavailable,
    StopReceipt,
    StopSource,
    StopUnavailable,
    TextAuthoritySource,
    TextReady,
    TextSubject,
)
from computer_use_agent.text_ports import (
    ApprovalRequest,
    TextGrant,
    TextIdentity,
    TextReading,
    TextTargetInfo,
)

if TYPE_CHECKING:
    from collections.abc import Coroutine

    from computer_use_agent.native_dispatch import DispatchPermit


REQUEST_TICKS = 5000
EXPIRY_TICKS = 10000
SECOND_POLICY_CHECK = 2


class Control:
    def __init__(self) -> None:
        self.now = 0.0
        self.permission = True
        self.thread = threading.get_ident()

    def __call__(self) -> float:
        assert threading.get_ident() == self.thread
        return self.now

    def allowed(self) -> bool:
        assert threading.get_ident() == self.thread
        return self.permission


def run(coro: Coroutine[object, object, None]) -> None:
    async def bounded() -> None:
        async with asyncio.timeout(10):
            await coro

    asyncio.run(bounded())


def setup() -> tuple[Control, LoopOwnedAuthority, AppSubject, StopSource]:
    control = Control()
    authority = LoopOwnedAuthority(
        AppAuthoritySource(asyncio.get_running_loop(), control, control),
        LoopOnlyProfile(),
    )
    return control, authority, AppSubject(AssetIdentity(), object()), StopSource(None)


def test_claim_once_and_live_owner_policy() -> None:
    async def case() -> None:
        control, authority, subject, stop = setup()
        lease = authority.owner.mint_app_lease(subject)
        permit = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
        ready = AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        control.permission = False
        denied = await permit.claim(ready)
        assert type(denied) is DispatchDenied
        assert denied.reason == "denied"
        control.permission = True
        assert type(await permit.claim(ready)) is DispatchDenied
        assert permit.claimed is False
        await stop.close()

    run(case())


def test_grant_is_one_shot_and_stop_cannot_erase_claim() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        lease = authority.owner.mint_app_lease(subject)
        permit = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
        ready = AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        grant = await permit.claim(ready)
        assert type(grant) is DispatchGrant
        assert permit.claimed is True
        assert permit.stop_unclaimed("cancelled").phase == "CLAIMED"
        with pytest.raises(ValueError, match="Invalid dispatch contract"):
            await permit.claim(ready)
        await stop.close()

    run(case())


@pytest.mark.parametrize(("now", "reason"), [(5.0, "budget"), (10.0, "budget")])
def test_original_deadline_applies_after_queue(now: float, reason: str) -> None:
    async def case() -> None:
        control, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        control.now = now
        result = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(result) is DispatchDenied
        assert result.reason == reason
        assert not permit.claimed
        await stop.close()

    run(case())


def test_revoke_generation_does_not_revive() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        lease = authority.owner.mint_app_lease(subject)
        permit = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
        authority.owner.revoke(lease)
        result = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(result) is DispatchDenied
        assert result.reason == "denied"
        await stop.close()

    run(case())


def test_consumed_event_clear_remains_cancelled() -> None:
    async def case() -> None:
        _, authority, subject, old_stop = setup()
        await old_stop.close()
        event = asyncio.Event()
        stop = StopSource(event)
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        event.set()
        await stop.wait_stopped()
        event.clear()
        result = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(result) is DispatchDenied
        assert result.reason == "cancelled"
        await stop.close()

    run(case())


def test_foreign_ticket_is_not_authority() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        value = await permit.claim(
            AppReady(DispatchTicket(), ApplicationReading(subject.asset, None))
        )
        assert type(value) is DispatchDenied
        assert value.reason == "unsupported"
        assert not permit.claimed
        assert permit.accepts_denial(value)
        await stop.close()

    run(case())


def test_revoke_and_stop_wake_waiter_and_cancellation_reaches_native_status() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        lease = authority.owner.mint_app_lease(subject)
        permit = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
        grant = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(grant) is DispatchGrant
        stop.cancel()
        await permit.wait_stopped()
        status = await asyncio.to_thread(permit.native_status, grant)
        assert status.phase == "CLAIMED"
        assert status.stopped is True
        assert status.deadlines is None
        authority.owner.revoke(lease)
        assert permit.claimed
        await stop.close()

    run(case())


@pytest.mark.parametrize("reason", ["denied", "stale", "budget", "unsupported"])
def test_non_cancel_stop_wakes_waiter(reason: str) -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        receipt = await asyncio.to_thread(permit.stop_unclaimed, reason)
        await permit.wait_stopped()
        assert receipt.phase == "STOPPED"
        assert not permit.claimed
        await stop.close()

    run(case())


@pytest.mark.parametrize("value", [True, -1, 1.0, float("nan"), float("inf"), 2**63])
def test_native_ticks_are_exact_bounded(value: object) -> None:
    with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
        NativeInstant(object(), object(), value)


def test_native_deadlines_require_same_domain_and_epoch() -> None:
    domain, epoch = object(), object()
    instant = NativeInstant(domain, epoch, 1)
    for other in [
        NativeInstant(object(), epoch, 2),
        NativeInstant(domain, object(), 2),
    ]:
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
            NativeDeadlines(instant, other)


class TestClockBridge:
    __test__ = False
    SCALE = 1000

    def __init__(self, clock: Control) -> None:
        self.bound_owner_clock: object = clock
        self.domain, self.epoch = object(), object()
        self.ticks = 0
        self.extension = 0
        self.foreign_epoch = False
        self.foreign_domain = False

    @property
    def recognized_domain_token(self) -> object:
        """Expose the fixture's fixed recognized domain."""
        return self.domain

    @property
    def recognized_epoch_token(self) -> object:
        """Expose the fixture's fixed recognized epoch."""
        return self.epoch

    def translate_owner_deadlines(
        self, deadline: float, expiry: float
    ) -> NativeDeadlines | DomainUnavailable:
        # This fixture has a known fixed integer relation. It does not certify
        # an arbitrary converter or a real macOS clock implementation.
        values = [deadline * self.SCALE, expiry * self.SCALE]
        if any(not math.isfinite(value) or not 0 <= value < 2**63 for value in values):
            return DomainUnavailable()
        ticks = [math.floor(value) + self.extension for value in values]
        if any(
            tick > value or tick < 0 for tick, value in zip(ticks, values, strict=True)
        ):
            return DomainUnavailable()
        return NativeDeadlines(
            NativeInstant(self.domain, self.epoch, ticks[0]),
            NativeInstant(self.domain, self.epoch, ticks[1]),
        )

    def native_now(self) -> NativeInstant:
        return NativeInstant(
            object() if self.foreign_domain else self.domain,
            object() if self.foreign_epoch else self.epoch,
            self.ticks,
        )


def test_actual_thread_native_claim_keeps_deadlines_and_owner_ports() -> None:
    async def case() -> None:
        control = Control()
        bridge = TestClockBridge(control)
        loop = asyncio.get_running_loop()
        authority = LoopOwnedAuthority(
            AppAuthoritySource(loop, control, control), NativeProfile(bridge)
        )
        subject, stop = AppSubject(AssetIdentity(), object()), StopSource(None)
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )

        def worker() -> None:
            assert threading.get_ident() != control.thread
            granted = asyncio.run_coroutine_threadsafe(
                permit.claim(
                    AppReady(permit.ticket, ApplicationReading(subject.asset, None))
                ),
                loop,
            ).result(timeout=2)
            assert type(granted) is DispatchGrant
            status = permit.native_status(granted)
            assert type(status.deadlines) is NativeDeadlines
            assert status.deadlines is granted.deadlines
            assert status.deadlines.request.ticks == REQUEST_TICKS
            assert status.deadlines.expiry.ticks == EXPIRY_TICKS
            assert bridge.native_now().ticks < status.deadlines.request.ticks

        await asyncio.to_thread(worker)
        await stop.close()

    run(case())


@pytest.mark.parametrize("case", ["clock", "epoch", "domain", "extension", "late"])
def test_native_profile_fails_closed_without_valid_original_cutoffs(case: str) -> None:
    async def check() -> None:
        control = Control()
        bridge = TestClockBridge(control)
        if case == "clock":
            bridge.bound_owner_clock = Control()
        elif case == "epoch":
            bridge.foreign_epoch = True
        elif case == "domain":
            bridge.foreign_domain = True
        elif case == "extension":
            bridge.extension = 1
        else:
            bridge.ticks = 5000
        authority = LoopOwnedAuthority(
            AppAuthoritySource(asyncio.get_running_loop(), control, control),
            NativeProfile(bridge),
        )
        subject, stop = AppSubject(AssetIdentity(), object()), StopSource(None)
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        denied = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(denied) is DispatchDenied
        assert denied.reason == "unsupported"
        assert not permit.claimed
        await stop.close()

    run(check())


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), 10**400])
def test_owner_deadline_rejects_nonfinite_without_coercion(value: object) -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
            authority.owner.mint_permit(
                subject,
                authority.owner.mint_app_lease(subject),
                cast("float", value),
                10.0,
                stop,
            )
        await stop.close()

    run(case())


def test_private_shapes_errors_and_reprs_do_not_echo_inputs() -> None:
    marker = "secret-marker"
    for constructor in [
        LoopOnlyProfile,
        DispatchTicket,
        DomainUnavailable,
        StopUnavailable,
        ReadStateUnavailable,
    ]:
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$") as error:
            constructor(**{marker: marker})
        assert marker not in str(error.value)
        assert marker not in repr(constructor())
    with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
        NativeInstant(object(), object())


def test_reentrant_owner_revoke_cannot_win_after_final_guard() -> None:
    async def case() -> None:
        control, authority, subject, stop = setup()
        lease = authority.owner.mint_app_lease(subject)
        permit = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
        count = 0

        def revoke_during_policy() -> bool:
            nonlocal count
            count += 1
            if count == SECOND_POLICY_CHECK:
                authority.owner.revoke(lease)
            return True

        control.allowed = revoke_during_policy  # type: ignore[method-assign]
        denied = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(denied) is DispatchDenied
        assert denied.reason == "denied"
        assert not permit.claimed
        await stop.close()

    run(case())


@pytest.mark.parametrize("kind", ["none", "asset", "ready", "unfinished", "terminated"])
def test_application_final_evidence_refuses_every_running_candidate(kind: str) -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        reading = None
        if kind == "asset":
            reading = ApplicationReading(AssetIdentity(), None)
        elif kind != "none":
            reading = ApplicationReading(
                subject.asset,
                InstanceIdentity(),
                finished_launching=kind == "ready",
                terminated=kind == "terminated",
            )
        denied = await permit.claim(AppReady(permit.ticket, reading))
        assert type(denied) is DispatchDenied
        assert denied.reason == ("unsupported" if kind == "none" else "target_changed")
        assert not permit.claimed
        await stop.close()

    run(case())


def text_subject() -> TextSubject:
    identity = TextIdentity()
    request = ApprovalRequest(identity, "old", "new", object(), object(), 0)
    return TextSubject(identity, "old", "new", TextGrant(request), object(), object())


class Approval:
    def __init__(self) -> None:
        self.valid_now = True
        self.thread = threading.get_ident()

    def valid(self, grant: TextGrant) -> bool:
        assert threading.get_ident() == self.thread
        return self.valid_now


@pytest.mark.parametrize(
    "kind",
    [
        "same",
        "changed",
        "desired",
        "unusable",
        "missing",
        "identity",
        "metadata",
        "revoked",
    ],
)
def test_exact_text_evidence_and_live_grant(kind: str) -> None:
    async def case() -> None:
        control, approval, subject, stop = (
            Control(),
            Approval(),
            text_subject(),
            StopSource(None),
        )
        authority = LoopOwnedAuthority(
            TextAuthoritySource(asyncio.get_running_loop(), control, approval, control),
            LoopOnlyProfile(),
        )
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_text_lease(subject), 5.0, 10.0, stop
        )
        info = TextTargetInfo(
            TextIdentity() if kind == "identity" else subject.identity,
            "text_field",
            enabled=True,
            writable=True,
            protected=kind == "unusable",
            supported=True,
        )
        reading = (
            None
            if kind in {"missing", "unusable"}
            else TextReading(
                replace(info, role="text_area" if kind == "metadata" else info.role),
                "new"
                if kind == "desired"
                else ("changed" if kind == "changed" else "old"),
            )
        )
        if kind == "revoked":
            approval.valid_now = False
        result = await permit.claim(TextReady(permit.ticket, info, reading))
        if kind == "same":
            assert type(result) is DispatchGrant
        else:
            assert type(result) is DispatchDenied
            reasons = {
                "changed": "content_changed",
                "desired": "content_changed",
                "identity": "target_changed",
                "revoked": "denied",
            }
            assert result.reason == reasons.get(kind, "unsupported")
            assert not permit.claimed
        await stop.close()

    run(case())


@pytest.mark.parametrize("value", [True, -1, 0.0, "0"])
def test_private_generation_shape_is_strict(value: object) -> None:
    with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
        OwnerLease(object(), AppSubject(AssetIdentity(), object()), value)
    with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
        NativeStatus("CLAIMED", stopped=False, generation=value, deadlines=None)


@pytest.mark.parametrize("reason", ["secret-marker", True, "timeout", "mismatch"])
def test_denial_reason_is_closed(reason: object) -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
            DispatchDenied(permit, permit.ticket, reason)
        await stop.close()

    run(case())


def test_forged_receipt_and_grant_cannot_become_dispatch_proof() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        forged = DispatchDenied(permit, permit.ticket, "unsupported")
        assert not permit.accepts_denial(forged)
        forged_grant = DispatchGrant(permit, subject, permit.ticket, 0, None)
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
            permit.native_status(forged_grant)
        await stop.close()

    run(case())


class HostileEquality:
    __hash__ = None  # type: ignore[assignment]

    def __eq__(self, _other: object) -> bool:
        message = "secret-marker"
        raise RuntimeError(message)


def test_hostile_equality_is_not_called_before_exact_shape() -> None:
    with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
        DomainUnavailable(HostileEquality())
    subject = text_subject()
    with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
        TextSubject(
            subject.identity,
            HostileEquality(),
            subject.desired,
            subject.grant,
            object(),
            object(),
        )


def test_stop_receipt_requires_exact_ledger_mint_and_same_permit() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        other_subject = AppSubject(AssetIdentity(), object())
        other = authority.owner.mint_permit(
            other_subject,
            authority.owner.mint_app_lease(other_subject),
            5.0,
            10.0,
            stop,
        )
        foreign_receipt = other.stop_unclaimed("denied")
        assert not permit.authenticates_stop(foreign_receipt)
        assert not permit.authenticates_stop(StopReceipt(permit, "STOPPED"))
        receipt = permit.stop_unclaimed("denied")
        assert permit.authenticates_stop(receipt)
        assert not permit.authenticates_stop(StopReceipt(permit, "STOPPED"))
        await stop.close()

    run(case())


def test_owner_stop_rejects_hostile_reason_and_permit_before_effects() -> None:
    async def case() -> None:
        _, authority, subject, stop = setup()
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
            authority.owner.stop(permit, cast("str", HostileEquality()))
        with pytest.raises(ValueError, match=r"^Invalid dispatch contract$"):
            authority.owner.stop(cast("DispatchPermit", HostileEquality()), "cancelled")
        assert not stop.cancelled()
        assert permit.owner_stop_reason is None
        await stop.close()

    run(case())


def test_consistent_but_unrecognized_native_pair_does_not_authorize_claim() -> None:
    async def case() -> None:
        control = Control()
        bridge = TestClockBridge(control)
        profile = NativeProfile(bridge)
        authority = LoopOwnedAuthority(
            AppAuthoritySource(asyncio.get_running_loop(), control, control),
            profile,
        )
        subject, stop = AppSubject(AssetIdentity(), object()), StopSource(None)
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        # Both deadlines and now agree with each other, but not with the pair
        # recognized when the frozen profile was bound.
        bridge.domain, bridge.epoch = object(), object()
        result = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert type(result) is DispatchDenied
        assert result.reason == "unsupported"
        assert not permit.claimed
        await stop.close()

    run(case())
