# Copyright 2026 Computer Use Agent contributors

import asyncio
import threading

from computer_use_agent.application_launch import ApplicationReading, AssetIdentity
from computer_use_agent.native_dispatch import (
    AppAuthoritySource,
    AppReady,
    AppSubject,
    DispatchDenied,
    DispatchGrant,
    DispatchPermit,
    LoopOnlyProfile,
    LoopOwnedAuthority,
    StopSource,
)

WATCHDOG = 3.0


class OwnerPolicy:
    def __init__(self) -> None:
        self.owner = threading.get_ident()

    def allowed(self) -> bool:
        assert threading.get_ident() == self.owner
        return True

    def clock(self) -> float:
        assert threading.get_ident() == self.owner
        return 0.0


def permit_on_owner() -> tuple[DispatchPermit, StopSource]:
    policy = OwnerPolicy()
    authority = LoopOwnedAuthority(
        AppAuthoritySource(asyncio.get_running_loop(), policy, policy.clock),
        LoopOnlyProfile(),
    )
    subject = AppSubject(AssetIdentity(), object())
    lease = authority.owner.mint_app_lease(subject)
    stop = StopSource(None)
    return authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop), stop


def ready_for(permit: DispatchPermit) -> AppReady:
    assert type(permit.subject) is AppSubject
    return AppReady(permit.ticket, ApplicationReading(permit.subject.asset, None))


def test_native_abandon_seals_before_queued_owner_claim() -> None:
    async def scenario() -> None:
        permit, stop = permit_on_owner()
        loop = asyncio.get_running_loop()
        queued, gate, sealed = asyncio.Event(), asyncio.Event(), asyncio.Event()
        allow_abandon = threading.Event()
        late_receipts: list[DispatchDenied | DispatchGrant] = []

        async def delayed_claim() -> DispatchDenied | DispatchGrant:
            queued.set()
            await gate.wait()
            receipt = await permit.claim(ready_for(permit))
            late_receipts.append(receipt)
            return receipt

        def native_worker() -> None:
            future = asyncio.run_coroutine_threadsafe(delayed_claim(), loop)
            assert allow_abandon.wait(WATCHDOG)
            receipt = permit.stop_unclaimed("budget")
            assert receipt.phase == "STOPPED"
            # A lost response is irrelevant only after authoritative sealing.
            assert not future.done()
            loop.call_soon_threadsafe(sealed.set)
            late = future.result(timeout=WATCHDOG)
            assert type(late) is DispatchDenied
            assert permit.accepts_denial(late)

        worker = asyncio.create_task(asyncio.to_thread(native_worker))
        try:
            await asyncio.wait_for(queued.wait(), WATCHDOG)
            allow_abandon.set()
            await asyncio.wait_for(sealed.wait(), WATCHDOG)
            await asyncio.wait_for(permit.wait_stopped(), WATCHDOG)
            assert not permit.claimed
            gate.set()
            await asyncio.wait_for(asyncio.shield(worker), WATCHDOG)
            assert len(late_receipts) == 1
            assert type(late_receipts[0]) is DispatchDenied
            assert late_receipts[0].reason == "budget"
            assert not permit.claimed
        finally:
            allow_abandon.set()
            gate.set()
            await asyncio.wait_for(asyncio.shield(worker), WATCHDOG)
            await stop.close()

    asyncio.run(scenario())


def test_native_abandon_after_owner_claim_never_proves_not_sent() -> None:
    async def scenario() -> None:
        permit, stop = permit_on_owner()
        loop = asyncio.get_running_loop()
        committed, sealed = asyncio.Event(), asyncio.Event()
        allow_abandon = threading.Event()

        async def claimed_but_response_lost() -> DispatchGrant:
            grant = await permit.claim(ready_for(permit))
            assert type(grant) is DispatchGrant
            committed.set()
            return grant

        def native_worker() -> None:
            future = asyncio.run_coroutine_threadsafe(claimed_but_response_lost(), loop)
            assert allow_abandon.wait(WATCHDOG)
            receipt = permit.stop_unclaimed("budget")
            assert receipt.phase == "CLAIMED"
            grant = future.result(timeout=WATCHDOG)
            status = permit.native_status(grant)
            assert status.phase == "CLAIMED"
            assert status.stopped
            loop.call_soon_threadsafe(sealed.set)

        worker = asyncio.create_task(asyncio.to_thread(native_worker))
        try:
            await asyncio.wait_for(committed.wait(), WATCHDOG)
            assert permit.claimed
            allow_abandon.set()
            await asyncio.wait_for(sealed.wait(), WATCHDOG)
            await asyncio.wait_for(worker, WATCHDOG)
            assert permit.claimed
        finally:
            allow_abandon.set()
            await asyncio.wait_for(asyncio.shield(worker), WATCHDOG)
            await stop.close()

    asyncio.run(scenario())
