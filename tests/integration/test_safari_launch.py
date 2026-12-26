# Copyright 2026 Computer Use Agent contributors

import asyncio
from typing import cast

from computer_use_agent.application_launch import (
    ApplicationReading,
    AssetIdentity,
    InstanceIdentity,
    InstanceReading,
    LaunchAccepted,
    LaunchSession,
    SelectedApplication,
)
from computer_use_agent.native_dispatch import (
    AppReady,
    AppSubject,
    DispatchDenied,
    DispatchPermit,
    LoopOnlyProfile,
)
from computer_use_agent.safari_execution import SafariExecutor

PLAN = "open_safari"


class Policy:
    permitted = True

    def allowed(self) -> bool:
        return self.permitted


class Launcher:
    def __init__(self) -> None:
        self.instance = InstanceIdentity()
        self.count = 0

    async def launch(
        self, subject: AppSubject, permit: DispatchPermit
    ) -> LaunchAccepted | DispatchDenied:
        grant = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        if isinstance(grant, DispatchDenied):
            return grant
        self.count += 1
        return LaunchAccepted(self.instance)


class Target:
    asset: AssetIdentity
    candidate: InstanceIdentity | None = None

    def __init__(self, asset: AssetIdentity) -> None:
        self.asset = asset

    changed = False

    async def inspect(self, asset: AssetIdentity) -> ApplicationReading:
        if self.changed:
            return ApplicationReading(AssetIdentity(), None)
        return ApplicationReading(
            asset, self.candidate, finished_launching=self.candidate is not None
        )


class Check:
    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.release.set()
        self.error = False
        self.swap = False

    async def read(
        self, asset: AssetIdentity, instance: InstanceIdentity
    ) -> InstanceReading:
        self.entered.set()
        await self.release.wait()
        if self.error:
            raise OSError
        return InstanceReading(
            asset,
            InstanceIdentity() if self.swap else instance,
            finished_launching=True,
            terminated=False,
        )


class Stand:
    def __init__(self) -> None:
        self.reader = Target(AssetIdentity())
        self.check = Check()
        self.policy = Policy()
        self.launcher = Launcher()

    def session(self) -> LaunchSession:
        return LaunchSession(
            SelectedApplication(self.reader.asset),
            self.reader,
            self.check,
            self.launcher,
            policy=self.policy,
            clock=lambda: 0.0,
            dispatch_profile=LoopOnlyProfile(),
        )


def test_launch_requires_allowed_target_and_verified_instance() -> None:
    async def run() -> None:
        stand = Stand()
        session = stand.session()
        executor = SafariExecutor(session, recovered=True)
        cancel = asyncio.Event()
        stand.policy.permitted = False
        assert (await executor.execute(PLAN, cancel)).reason == "denied"
        stand.policy.permitted = True
        stand.reader.changed = True
        assert (await executor.execute(PLAN, cancel)).reason == "target_changed"
        stand.reader.changed = False
        stand.reader.candidate = stand.launcher.instance
        running = await executor.execute(PLAN, cancel)
        assert running.verified
        assert running.reason == "already_running"
        assert stand.check.entered.is_set()
        assert stand.launcher.count == 0
        stand.reader.candidate = None
        stand.check.entered.clear()
        stand.check.release.clear()
        task = asyncio.create_task(executor.execute(PLAN, cancel))
        await asyncio.wait_for(stand.check.entered.wait(), timeout=2)
        assert not task.done()
        assert (await executor.execute(PLAN, cancel)).reason == "busy"
        stand.check.release.set()
        confirmed = await task
        assert confirmed.verified
        assert confirmed.reason == "launch_confirmed"
        assert stand.launcher.count == 1
        stand.check.swap = True
        mismatch = await executor.execute(PLAN, cancel)
        assert not mismatch.verified
        assert mismatch.effect == "unknown"
        await session.drain()

    asyncio.run(run())


def test_cancellation_and_restart_require_reconciliation() -> None:
    async def run() -> None:
        stand = Stand()
        session = stand.session()
        executor = SafariExecutor(session, recovered=True)
        cancel = asyncio.Event()
        cancel.set()
        before = await executor.execute(PLAN, cancel)
        assert (before.reason, before.effect) == ("cancelled", "not_sent")
        assert stand.launcher.count == 0
        cancel = asyncio.Event()
        stand.check.release.clear()
        task = asyncio.create_task(executor.execute(PLAN, cancel))
        await asyncio.wait_for(stand.check.entered.wait(), timeout=2)
        cancel.set()
        stand.check.error = True
        stand.check.release.set()
        after = await task
        assert (after.reason, after.effect) == ("cancelled", "unknown")
        await session.drain()
        fresh = asyncio.Event()
        assert (await executor.execute(PLAN, fresh)).reason == "pending_review"
        assert not await session.reconcile(fresh)
        assert (await executor.execute(PLAN, fresh)).reason == "pending_review"
        replacement = stand.session()
        blocked = [SafariExecutor(replacement)] + [
            SafariExecutor(replacement, recovered=cast("bool", value))
            for value in (False, 1, "true", None)
        ]
        for controller in blocked:
            result = await controller.execute(PLAN, fresh)
            assert (result.reason, result.effect) == ("pending_review", "not_sent")
        stand.check.error = False
        assert await session.reconcile(fresh)
        assert (await blocked[0].execute(PLAN, fresh)).reason == "pending_review"
        assert stand.launcher.count == 1
        stand.reader.candidate = stand.launcher.instance
        assert (await executor.execute(PLAN, fresh)).reason == "already_running"
        restored = SafariExecutor(replacement, recovered=True)
        assert (await restored.execute(PLAN, fresh)).reason == "already_running"
        assert stand.launcher.count == 1
        await replacement.drain()
        await session.drain()

    asyncio.run(run())
