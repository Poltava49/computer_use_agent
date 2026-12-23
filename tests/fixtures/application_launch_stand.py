# Copyright 2026 Computer Use Agent contributors
"""Exercise the installed launch core through separate fake read/write ports."""

import asyncio
import json
import sys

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
    DispatchPermit,
    LoopOnlyProfile,
)

MARKER = "private-marker"
FINAL_READ = 2
TTL = 10.0


class Control:
    def allowed(self) -> bool:
        return True

    def __call__(self) -> float:
        return 0.0


class Reader:
    def __init__(self, asset: AssetIdentity) -> None:
        self.asset = asset
        self.candidate: InstanceIdentity | None = None

    async def inspect(self, asset: AssetIdentity) -> ApplicationReading:
        return ApplicationReading(
            asset,
            self.candidate,
            finished_launching=self.candidate is not None,
            terminated=False,
        )


class Verifier:
    def __init__(self) -> None:
        self.ready = True

    async def read(
        self, asset: AssetIdentity, instance: InstanceIdentity
    ) -> InstanceReading:
        return InstanceReading(
            asset, instance, finished_launching=self.ready, terminated=False
        )


class Launcher:
    def __init__(self, instance: InstanceIdentity) -> None:
        self.instance = instance
        self.count = 0
        self.entered = asyncio.Event()
        self.release: asyncio.Event | None = None
        self.lose_callback = False

    async def launch(
        self, subject: AppSubject, permit: DispatchPermit
    ) -> LaunchAccepted | DispatchDenied:
        claimed = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        if type(claimed) is DispatchDenied:
            return claimed
        self.count += 1
        self.entered.set()
        if self.release:
            await self.release.wait()
        if self.lose_callback:
            raise OSError(MARKER)
        return LaunchAccepted(self.instance)


def failure(value: LaunchOffer | LaunchResult) -> LaunchResult:
    assert isinstance(value, LaunchResult)
    return value


def request(session: LaunchSession) -> LaunchRequest:
    offer = session.prepare()
    assert isinstance(offer, LaunchOffer)
    return LaunchRequest(offer.launch_id)


async def main() -> None:
    asset, instance = AssetIdentity(), InstanceIdentity()
    reader, verifier, launcher = Reader(asset), Verifier(), Launcher(instance)
    control = Control()
    session = LaunchSession(
        SelectedApplication(asset),
        reader,
        verifier,
        launcher,
        policy=control,
        clock=control,
        dispatch_profile=LoopOnlyProfile(),
    )
    reasons = []
    reasons.append((await session.launch(request(session), asyncio.Event())).reason)
    reader.candidate = instance
    reasons.append((await session.launch(request(session), asyncio.Event())).reason)
    assert launcher.count == 1
    reader.candidate = None
    verifier.ready = False
    uncertain = await session.launch(request(session), asyncio.Event())
    reasons.append(uncertain.reason)
    assert failure(session.prepare()).reason == "pending_review"
    assert not await session.reconcile(asyncio.Event())
    verifier.ready = True
    assert await session.reconcile(asyncio.Event())
    assert uncertain.effect == "unknown"
    launcher.release = asyncio.Event()
    launcher.entered.clear()
    cancelled = asyncio.Event()
    task = asyncio.create_task(session.launch(request(session), cancelled))
    await launcher.entered.wait()
    cancelled.set()
    late = await task
    reasons.append(late.reason)
    launcher.release.set()
    await session.drain()
    assert late.effect == "unknown"
    assert await session.reconcile(asyncio.Event())
    launcher.lose_callback = True
    reasons.append((await session.launch(request(session), asyncio.Event())).reason)
    assert not await session.reconcile(asyncio.Event())
    assert failure(session.prepare()).reason == "pending_review"
    await session.drain()
    sys.stdout.write(json.dumps({"reasons": reasons, "attempts": launcher.count}))


if __name__ == "__main__":
    asyncio.run(main())
