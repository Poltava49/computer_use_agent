# Copyright 2026 Computer Use Agent contributors
"""Exercise installed dispatch across a real worker and a bounded fake helper."""

import asyncio
import json
import sys
import threading

from computer_use_agent.application_launch import (
    ApplicationReading,
    AssetIdentity,
    InstanceIdentity,
    InstanceReading,
    LaunchAccepted,
    LaunchSession,
    SelectedApplication,
)
from computer_use_agent.application_launch_contracts import (
    LaunchOffer,
    LaunchRequest,
    LaunchResult,
)
from computer_use_agent.native_dispatch import (
    AppReady,
    AppSubject,
    DispatchDenied,
    DispatchGrant,
    DispatchPermit,
    DispatchTicket,
    NativeDeadlines,
    NativeInstant,
    NativeProfile,
)

WAIT = 3.0
TICKS = 1000


class OwnerClock:
    def __init__(self) -> None:
        self.owner = threading.get_ident()
        self.value = 0.0

    def __call__(self) -> float:
        assert threading.get_ident() == self.owner
        return self.value


class Policy:
    def __init__(self) -> None:
        self.owner = threading.get_ident()
        self.reads = 0

    def allowed(self) -> bool:
        assert threading.get_ident() == self.owner
        self.reads += 1
        return True


class FixtureClockBridge:
    """Use a known fixture epoch; never call the owner Clock from the worker."""

    def __init__(self, clock: OwnerClock) -> None:
        self.bound_owner_clock = clock
        self.domain, self.epoch = object(), object()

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
    ) -> NativeDeadlines:
        return NativeDeadlines(
            NativeInstant(self.domain, self.epoch, int(deadline * TICKS)),
            NativeInstant(self.domain, self.epoch, int(expiry * TICKS)),
        )

    def native_now(self) -> NativeInstant:
        # Gate release synchronizes the fixture value before the worker reads it.
        return NativeInstant(
            self.domain, self.epoch, int(self.bound_owner_clock.value * TICKS)
        )


class Reader:
    async def inspect(self, asset: AssetIdentity) -> ApplicationReading:
        return ApplicationReading(asset, None)


class Verifier:
    def __init__(self) -> None:
        self.reads = 0

    async def read(
        self, asset: AssetIdentity, instance: InstanceIdentity
    ) -> InstanceReading:
        self.reads += 1
        return InstanceReading(
            asset, instance, finished_launching=True, terminated=False
        )


class ThreadLauncher:
    def __init__(self, bridge: FixtureClockBridge) -> None:
        self.bridge = bridge
        self.queued = asyncio.Event()
        self.release = threading.Event()
        self.attempts = 0
        self.instance = InstanceIdentity()

    def _work(
        self,
        loop: asyncio.AbstractEventLoop,
        subject: AppSubject,
        permit: DispatchPermit,
    ) -> LaunchAccepted | DispatchDenied:
        assert threading.get_ident() != self.bridge.bound_owner_clock.owner
        loop.call_soon_threadsafe(self.queued.set)
        assert self.release.wait(WAIT)
        ready = AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        future = asyncio.run_coroutine_threadsafe(permit.claim(ready), loop)
        claim = future.result(timeout=WAIT)
        if type(claim) is DispatchDenied:
            assert permit.accepts_denial(claim)
            return claim
        assert type(claim) is DispatchGrant
        status = permit.native_status(claim)
        assert not status.stopped
        assert status.deadlines is not None
        now = self.bridge.native_now()
        assert now.domain_token is status.deadlines.request.domain_token
        assert now.epoch_token is status.deadlines.request.epoch_token
        assert now.ticks < status.deadlines.request.ticks
        assert now.ticks < status.deadlines.expiry.ticks
        self.attempts += 1
        return LaunchAccepted(self.instance)

    async def launch(
        self, subject: AppSubject, permit: DispatchPermit
    ) -> LaunchAccepted | DispatchDenied:
        return await asyncio.to_thread(
            self._work, asyncio.get_running_loop(), subject, permit
        )


class HelperLauncher:
    def __init__(self, *, foreign: bool) -> None:
        self.foreign = foreign
        self.attempts = 0
        self.ready: asyncio.Queue[AppReady] = asyncio.Queue(maxsize=1)

    async def launch(
        self, subject: AppSubject, permit: DispatchPermit
    ) -> LaunchAccepted | DispatchDenied:
        ticket = DispatchTicket() if self.foreign else permit.ticket
        await self.ready.put(AppReady(ticket, ApplicationReading(subject.asset, None)))
        claim = await permit.claim(await self.ready.get())
        if type(claim) is DispatchDenied:
            return claim
        assert type(claim) is DispatchGrant
        self.attempts += 1
        # A lost completion is uncertainty even though this fixture knows the count.
        message = "private-completion-marker"
        raise OSError(message)


def request(session: LaunchSession) -> LaunchRequest:
    offer = session.prepare()
    assert type(offer) is LaunchOffer
    return LaunchRequest(offer.launch_id)


async def thread_case(mode: str) -> tuple[str, int, int]:
    clock, policy = OwnerClock(), Policy()
    bridge = FixtureClockBridge(clock)
    launcher, verifier = ThreadLauncher(bridge), Verifier()
    session = LaunchSession(
        SelectedApplication(AssetIdentity()),
        Reader(),
        verifier,
        launcher,
        policy=policy,
        clock=clock,
        dispatch_profile=NativeProfile(bridge),
    )
    cancelled = asyncio.Event()
    task = asyncio.create_task(session.launch(request(session), cancelled))
    try:
        await asyncio.wait_for(launcher.queued.wait(), WAIT)
        if mode == "cancel":
            cancelled.set()
            result = await asyncio.wait_for(asyncio.shield(task), WAIT)
            assert (result.reason, result.effect) == ("cancelled", "not_sent")
            retiring = session.prepare()
            assert type(retiring) is LaunchResult
            assert retiring.reason == "busy"
        else:
            if mode == "budget":
                clock.value = 5.0
            launcher.release.set()
            result = await asyncio.wait_for(asyncio.shield(task), WAIT)
    finally:
        launcher.release.set()
        await session.drain()
    assert policy.reads > 0
    if mode == "confirmed":
        assert (result.reason, result.effect) == ("launch_confirmed", "applied")
        assert result.verified
        assert launcher.attempts == verifier.reads == 1
    else:
        assert (result.reason, result.effect) == (
            "cancelled" if mode == "cancel" else "budget",
            "not_sent",
        )
        assert launcher.attempts == verifier.reads == 0
    assert type(session.prepare()) is LaunchOffer
    return result.reason, launcher.attempts, verifier.reads


async def helper_case(*, foreign: bool) -> tuple[str, int]:
    clock, policy = OwnerClock(), Policy()
    launcher, verifier = HelperLauncher(foreign=foreign), Verifier()
    session = LaunchSession(
        SelectedApplication(AssetIdentity()),
        Reader(),
        verifier,
        launcher,
        policy=policy,
        clock=clock,
        dispatch_profile=NativeProfile(FixtureClockBridge(clock)),
    )
    result = await session.launch(request(session), asyncio.Event())
    await session.drain()
    assert verifier.reads == 0
    if foreign:
        assert (result.reason, result.effect) == ("unsupported", "not_sent")
        assert launcher.attempts == 0
        assert type(session.prepare()) is LaunchOffer
    else:
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert launcher.attempts == 1
        pending = session.prepare()
        assert type(pending) is LaunchResult
        assert pending.reason == "pending_review"
        assert not await session.reconcile(asyncio.Event())
        assert result.effect == "unknown"
    return result.reason, launcher.attempts


async def main() -> None:
    threads = [await thread_case(mode) for mode in ("confirmed", "cancel", "budget")]
    helpers = [await helper_case(foreign=foreign) for foreign in (False, True)]
    sys.stdout.write(
        json.dumps(
            {
                "thread_reasons": [row[0] for row in threads],
                "helper_reasons": [row[0] for row in helpers],
                "attempts": sum(row[1] for row in threads + helpers),
                "independent_checks": sum(row[2] for row in threads),
            }
        )
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:  # noqa: BLE001
        # A failed owned fixture must not print private completion diagnostics.
        sys.stderr.write("native_dispatch_fixture_failed\n")
        raise SystemExit(1) from None
