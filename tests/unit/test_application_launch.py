# Copyright 2026 Computer Use Agent contributors

import asyncio
import threading
from contextlib import suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

import pytest

from computer_use_agent.application_launch import (
    ApplicationReading,
    AssetIdentity,
    InstanceIdentity,
    InstanceReading,
    LaunchAccepted,
    LaunchRejected,
    LaunchSession,
    LaunchTargetChangedError,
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
    LoopOnlyProfile,
    StopReceipt,
    StopUnavailable,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine

MARKER = "private-marker"
FINAL_READ = 2
TTL = 10.0


class Control:
    def __init__(self) -> None:
        self.now = 0.0
        self.permission = True

    def __call__(self) -> float:
        return self.now

    def allowed(self) -> bool:
        return self.permission


class Reader:
    def __init__(self, asset: AssetIdentity) -> None:
        self.value: ApplicationReading | None = ApplicationReading(asset, None)
        self.calls = 0
        self.hook: Callable[[int], Awaitable[None]] | None = None
        self.error: Exception | None = None

    async def inspect(self, asset: AssetIdentity) -> ApplicationReading | None:
        self.calls += 1
        if self.hook:
            await self.hook(self.calls)
        if self.error:
            raise self.error
        return self.value


class Verifier:
    def __init__(self, asset: AssetIdentity, instance: InstanceIdentity) -> None:
        self.value: InstanceReading | None = InstanceReading(
            asset, instance, finished_launching=True, terminated=False
        )
        self.calls = 0
        self.hook: Callable[[], Awaitable[None]] | None = None
        self.error: Exception | None = None

    async def read(
        self, asset: AssetIdentity, instance: InstanceIdentity
    ) -> InstanceReading | None:
        self.calls += 1
        if self.hook:
            await self.hook()
        if self.error:
            raise self.error
        return self.value


class Launcher:
    def __init__(self, instance: InstanceIdentity) -> None:
        self.value: LaunchAccepted | LaunchRejected = LaunchAccepted(instance)
        self.calls = 0
        self.entered = asyncio.Event()
        self.release: asyncio.Event | None = None
        self.error: Exception | None = None

    async def launch(
        self, subject: AppSubject, permit: DispatchPermit
    ) -> LaunchAccepted | LaunchRejected | DispatchDenied:
        claimed = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        if type(claimed) is DispatchDenied:
            return claimed
        self.calls += 1
        self.entered.set()
        if self.release:
            await self.release.wait()
        if self.error:
            raise self.error
        return self.value


@dataclass
class Rig:
    asset: AssetIdentity
    instance: InstanceIdentity
    control: Control
    reader: Reader
    verifier: Verifier
    launcher: Launcher
    session: LaunchSession


def rig() -> Rig:
    asset, instance = AssetIdentity(), InstanceIdentity()
    control = Control()
    reader, verifier, launcher = (
        Reader(asset),
        Verifier(asset, instance),
        Launcher(instance),
    )
    session = LaunchSession(
        SelectedApplication(asset),
        reader,
        verifier,
        launcher,
        policy=control,
        clock=control,
        dispatch_profile=LoopOnlyProfile(),
    )
    return Rig(asset, instance, control, reader, verifier, launcher, session)


def failure(value: LaunchOffer | LaunchResult) -> LaunchResult:
    assert isinstance(value, LaunchResult)
    return value


def configure_verifier(r: Rig, kind: str) -> None:
    readings: dict[str, InstanceReading | None] = {
        "none": None,
        "asset": InstanceReading(
            AssetIdentity(), r.instance, finished_launching=True, terminated=False
        ),
        "instance": InstanceReading(
            r.asset, InstanceIdentity(), finished_launching=True, terminated=False
        ),
        "unfinished": InstanceReading(
            r.asset, r.instance, finished_launching=False, terminated=False
        ),
        "terminated": InstanceReading(
            r.asset, r.instance, finished_launching=True, terminated=True
        ),
    }
    if kind in readings:
        r.verifier.value = readings[kind]
    if kind == "error":
        r.verifier.error = RuntimeError(MARKER)


def run_case(case: "Coroutine[object, object, None]") -> None:
    async def bounded() -> None:
        loop = asyncio.get_running_loop()
        expired = False

        def expire() -> None:
            nonlocal expired
            expired = True
            for task in asyncio.all_tasks(loop):
                task.cancel()

        # Real time remains independent of the fake event-loop clock in timeout cases.
        watchdog = threading.Timer(10.0, lambda: loop.call_soon_threadsafe(expire))
        watchdog.daemon = True
        watchdog.start()
        try:
            try:
                await case
            except asyncio.CancelledError:
                if not expired:
                    raise
            if expired:
                message = "async case exceeded watchdog"
                raise AssertionError(message)
        finally:
            watchdog.cancel()

    asyncio.run(bounded())


def cancel_with_failure(r: Rig, failure: str, cancelled: asyncio.Event) -> None:
    cancelled.set()
    if failure == "denied":
        r.control.permission = False
    elif failure == "timeout":
        r.control.now = 5.0
    elif failure == "error":
        raise RuntimeError(MARKER)


def request(session: LaunchSession) -> LaunchRequest:
    offer = session.prepare()
    assert isinstance(offer, LaunchOffer)
    return LaunchRequest(offer.launch_id)


async def ready() -> None:
    await asyncio.sleep(0)


def test_prepare_and_one_shot_identity() -> None:
    async def exercise() -> None:
        r = rig()
        old = request(r.session)
        current = request(r.session)
        assert old != current
        assert (await r.session.launch(old, asyncio.Event())).reason == "stale"
        result = await r.session.launch(current, asyncio.Event())
        assert result.to_dict() == {
            "status": "completed",
            "verified": True,
            "effect": "applied",
            "reason": "launch_confirmed",
        }
        assert r.launcher.calls == 1
        assert r.reader.calls == FINAL_READ
        assert r.verifier.calls == 1
        assert (await r.session.launch(current, asyncio.Event())).reason == "stale"
        await r.session.drain()
        assert r.launcher.calls == 1

    run_case(exercise())


@pytest.mark.parametrize("now", [9.999, 10.0, 10.001])
def test_offer_boundary(now: float) -> None:
    async def exercise() -> None:
        r = rig()
        req = request(r.session)
        r.control.now = now
        result = await r.session.launch(req, asyncio.Event())
        assert result.reason == ("launch_confirmed" if now < TTL else "stale")
        assert r.launcher.calls == int(now < TTL)

    run_case(exercise())


@pytest.mark.parametrize("read_number", [1, 2])
@pytest.mark.parametrize(
    "change", ["ttl", "budget", "denied", "asset", "candidate", "cancelled"]
)
def test_guards_after_each_reader_await(read_number: int, change: str) -> None:
    async def exercise() -> None:
        r = rig()
        req = request(r.session)
        r.control.now = 9.0 if change == "ttl" else 0.0
        cancelled = asyncio.Event()

        async def hook(number: int) -> None:
            await ready()
            if number != read_number:
                return
            if change == "ttl":
                r.control.now = 10.0
            elif change == "budget":
                r.control.now += 5.0
            elif change == "denied":
                r.control.permission = False
            elif change == "asset":
                r.reader.value = ApplicationReading(AssetIdentity(), None)
            elif change == "candidate":
                r.reader.value = ApplicationReading(
                    r.asset, r.instance, finished_launching=True, terminated=False
                )
            else:
                cancelled.set()

        r.reader.hook = hook
        result = await r.session.launch(req, cancelled)
        expected = {
            "ttl": "stale",
            "budget": "budget",
            "denied": "denied",
            "asset": "target_changed",
            "candidate": "already_running" if read_number == 1 else "target_changed",
            "cancelled": "cancelled",
        }[change]
        assert result.reason == expected
        assert result.effect == "not_sent"
        assert r.launcher.calls == 0
        await r.session.drain()

    run_case(exercise())


@pytest.mark.parametrize(
    "kind", ["unfinished", "terminated", "ambiguous", "unavailable"]
)
def test_existing_unsupported_has_no_fallback(kind: str) -> None:
    async def exercise() -> None:
        r = rig()
        r.reader.value = (
            None
            if kind in {"ambiguous", "unavailable"}
            else ApplicationReading(
                r.asset,
                r.instance,
                finished_launching=kind == "terminated",
                terminated=kind == "terminated",
            )
        )
        result = await r.session.launch(request(r.session), asyncio.Event())
        assert result.reason == "unsupported"
        assert r.launcher.calls == 0
        assert r.verifier.calls == 0

    run_case(exercise())


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "asset",
        "instance",
        "unfinished",
        "terminated",
        "error",
        "ttl",
        "cancelled",
    ],
)
def test_already_running_needs_independent_proof(change: str) -> None:
    async def exercise() -> None:
        r = rig()
        r.reader.value = ApplicationReading(
            r.asset, r.instance, finished_launching=True, terminated=False
        )
        req = request(r.session)
        r.control.now = 9.0 if change == "ttl" else 0.0
        cancelled = asyncio.Event()
        configure_verifier(r, change)

        async def hook() -> None:
            await ready()
            if change == "ttl":
                r.control.now = 10.0
            if change == "cancelled":
                cancelled.set()

        r.verifier.hook = hook
        result = await r.session.launch(req, cancelled)
        expected = (
            "target_changed" if change in {"asset", "instance"} else "unsupported"
        )
        if change == "ttl":
            expected = "stale"
        elif change == "cancelled":
            expected = "cancelled"
        assert result.reason == expected
        assert r.verifier.calls == 1
        assert r.launcher.calls == 0

    run_case(exercise())


def test_already_running_success() -> None:
    async def exercise() -> None:
        r = rig()
        r.reader.value = ApplicationReading(
            r.asset, r.instance, finished_launching=True, terminated=False
        )
        result = await r.session.launch(request(r.session), asyncio.Event())
        assert result.reason == "already_running"
        assert result.verified
        assert result.effect == "not_sent"
        assert r.verifier.calls == 1
        assert r.launcher.calls == 0

    run_case(exercise())


@pytest.mark.parametrize(
    "kind",
    [
        "none",
        "asset",
        "instance",
        "unfinished",
        "terminated",
        "error",
        "denied",
        "timeout",
    ],
)
def test_ack_is_not_postcondition(kind: str) -> None:
    async def exercise() -> None:
        r = rig()
        configure_verifier(r, kind)

        async def hook() -> None:
            await ready()
            if kind == "denied":
                r.control.permission = False
            if kind == "timeout":
                r.control.now = 5.0

        r.verifier.hook = hook
        result = await r.session.launch(request(r.session), asyncio.Event())
        assert result.reason == ("timeout" if kind == "timeout" else "mismatch")
        assert result.effect == "unknown"
        assert not result.verified
        r.control.permission = True
        assert failure(r.session.prepare()).reason == "pending_review"
        assert await r.session.reconcile(asyncio.Event()) is (
            kind in {"terminated", "timeout"}
        )
        assert result.effect == "unknown"
        assert r.launcher.calls == 1

    run_case(exercise())


@pytest.mark.parametrize("kind", ["rejected", "error", "target_changed"])
def test_writer_refusal_and_exception(kind: str) -> None:
    async def exercise() -> None:
        r = rig()
        if kind == "rejected":
            r.launcher.value = LaunchRejected()
        else:
            r.launcher.error = (
                LaunchTargetChangedError("private-marker")
                if kind == "target_changed"
                else RuntimeError("private-marker")
            )
        result = await r.session.launch(request(r.session), asyncio.Event())
        assert result.reason == ("rejected" if kind == "rejected" else "mismatch")
        assert result.effect == ("not_applied" if kind == "rejected" else "unknown")
        assert r.launcher.calls == 1
        assert r.verifier.calls == 0
        assert "private-marker" not in repr(result)
        assert await r.session.reconcile(asyncio.Event()) is (kind == "rejected")

    run_case(exercise())


@pytest.mark.parametrize("kind", ["event", "task"])
def test_busy_and_pending_drain_late_hint(kind: str) -> None:
    async def exercise() -> None:
        r = rig()
        r.launcher.release = asyncio.Event()
        cancelled = asyncio.Event()
        req = request(r.session)
        task = asyncio.create_task(r.session.launch(req, cancelled))
        await r.launcher.entered.wait()
        assert failure(r.session.prepare()).reason == "busy"
        assert (await r.session.launch(req, asyncio.Event())).reason == "busy"
        if kind == "event":
            cancelled.set()
        else:
            task.cancel()
        result = await task
        assert result.reason == "cancelled"
        assert result.effect == "unknown"
        assert failure(r.session.prepare()).reason == "pending_review"
        assert (await r.session.launch(req, asyncio.Event())).reason == "pending_review"
        assert not await r.session.reconcile(asyncio.Event())
        r.launcher.release.set()
        await r.session.drain()
        assert result.reason == "cancelled"
        assert r.launcher.calls == 1
        assert await r.session.reconcile(asyncio.Event())
        assert isinstance(r.session.prepare(), LaunchOffer)
        assert r.launcher.calls == 1

    run_case(exercise())


@pytest.mark.parametrize("late", ["error", "rejected", "ready", "terminated"])
def test_timeout_late_worker_and_drain(
    late: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def exercise() -> None:
        r = rig()
        monkeypatch.setattr(asyncio.get_running_loop(), "time", r.control)
        r.launcher.release = asyncio.Event()
        if late == "error":
            r.launcher.error = RuntimeError("private-marker")
        elif late == "rejected":
            r.launcher.value = LaunchRejected()
        elif late == "terminated":
            r.verifier.value = InstanceReading(
                r.asset, r.instance, finished_launching=False, terminated=True
            )
        req = request(r.session)
        task = asyncio.create_task(r.session.launch(req, asyncio.Event()))
        await r.launcher.entered.wait()
        r.control.now = 5.0
        await ready()
        await ready()
        result = await task
        assert result.reason == "timeout"
        assert result.effect == "unknown"
        r.launcher.release.set()
        await r.session.drain()
        assert result.reason == "timeout"
        assert r.launcher.calls == 1
        assert await r.session.reconcile(asyncio.Event()) is (
            late in {"ready", "terminated"}
        )
        assert r.launcher.calls == 1

    run_case(exercise())


@pytest.mark.parametrize("kind", ["event", "task"])
def test_cancelled_worker_queue_cannot_launch(kind: str) -> None:
    async def exercise() -> None:
        r = rig()
        entered, release = asyncio.Event(), asyncio.Event()
        cancelled = asyncio.Event()

        async def hook(number: int) -> None:
            if number == FINAL_READ:
                entered.set()
                await release.wait()

        r.reader.hook = hook
        task = asyncio.create_task(r.session.launch(request(r.session), cancelled))
        await entered.wait()
        if kind == "event":
            cancelled.set()
        else:
            task.cancel()
        result = await task
        assert result.reason == "cancelled"
        assert result.effect == "not_sent"
        assert failure(r.session.prepare()).reason == "busy"
        release.set()
        await r.session.drain()
        assert r.launcher.calls == 0
        assert isinstance(r.session.prepare(), LaunchOffer)

    run_case(exercise())


def test_drain_cancellation_preserves_worker() -> None:
    async def exercise() -> None:
        r = rig()
        r.launcher.release = asyncio.Event()
        cancelled = asyncio.Event()
        task = asyncio.create_task(r.session.launch(request(r.session), cancelled))
        await r.launcher.entered.wait()
        cancelled.set()
        result = await task
        draining = asyncio.create_task(r.session.drain())
        await ready()
        draining.cancel()
        await ready()
        assert not draining.done()
        r.launcher.release.set()
        with pytest.raises(asyncio.CancelledError):
            await draining
        assert r.launcher.calls == 1
        assert result.effect == "unknown"
        assert failure(r.session.prepare()).reason == "pending_review"

    run_case(exercise())


@pytest.mark.parametrize("where", ["reader", "verifier", "launcher"])
@pytest.mark.parametrize("failure", ["error", "denied", "timeout", "rejected"])
def test_accepted_cancellation_wins(where: str, failure: str) -> None:
    async def exercise() -> None:
        r = rig()
        cancelled = asyncio.Event()
        if failure == "rejected":
            r.launcher.value = LaunchRejected()

        async def change() -> None:
            cancel_with_failure(r, failure, cancelled)

        async def reader_hook(number: int) -> None:
            await change()

        if where == "reader":
            r.reader.hook = reader_hook
        elif where == "verifier":
            r.verifier.hook = change
        else:
            r.launcher.release = asyncio.Event()
        task = asyncio.create_task(r.session.launch(request(r.session), cancelled))
        if where == "launcher":
            await r.launcher.entered.wait()
            try:
                cancel_with_failure(r, failure, cancelled)
            except RuntimeError as error:
                r.launcher.error = error
            assert r.launcher.release is not None
            r.launcher.release.set()
        result = await task
        # Rejection skips verifier, so its cancellation hook was never accepted.
        expected = (
            "rejected" if where == "verifier" and failure == "rejected" else "cancelled"
        )
        assert result.reason == expected
        assert r.launcher.calls == int(where != "reader")
        await r.session.drain()
        assert result.reason == expected

    run_case(exercise())


@pytest.mark.parametrize(
    "change",
    ["denied", "cancelled", "timeout", "error", "asset", "instance", "unfinished"],
)
def test_reconciliation_failure_retains_pending(change: str) -> None:
    async def exercise() -> None:
        r = rig()
        r.verifier.value = None
        result = await r.session.launch(request(r.session), asyncio.Event())
        assert result.reason == "mismatch"
        cancelled = asyncio.Event()
        r.verifier.value = InstanceReading(
            r.asset, r.instance, finished_launching=True, terminated=False
        )

        async def hook() -> None:
            await ready()
            if change == "denied":
                r.control.permission = False
            elif change == "cancelled":
                cancelled.set()
            elif change == "timeout":
                r.control.now += 5.0
            elif change == "error":
                raise RuntimeError(MARKER)

        r.verifier.hook = hook
        if change == "asset":
            r.verifier.value = InstanceReading(
                AssetIdentity(), r.instance, finished_launching=True, terminated=False
            )
        elif change == "instance":
            r.verifier.value = InstanceReading(
                r.asset, InstanceIdentity(), finished_launching=True, terminated=False
            )
        elif change == "unfinished":
            r.verifier.value = InstanceReading(
                r.asset, r.instance, finished_launching=False, terminated=False
            )
        assert not await r.session.reconcile(cancelled)
        assert result.reason == "mismatch"
        r.control.permission = True
        assert failure(r.session.prepare()).reason == "pending_review"
        assert r.launcher.calls == 1

    run_case(exercise())


def test_prepare_denial_revokes_old_offer() -> None:
    async def exercise() -> None:
        r = rig()
        old = request(r.session)
        r.control.permission = False
        assert failure(r.session.prepare()).reason == "denied"
        assert (await r.session.launch(old, asyncio.Event())).reason == "denied"
        r.control.permission = True
        assert (await r.session.launch(old, asyncio.Event())).reason == "stale"
        assert r.launcher.calls == 0

    run_case(exercise())


def test_private_representations_and_errors() -> None:
    r = rig()
    private = [
        r.asset,
        r.instance,
        r.session,
        SelectedApplication(r.asset),
        ApplicationReading(
            r.asset, r.instance, finished_launching=True, terminated=False
        ),
        InstanceReading(r.asset, r.instance, finished_launching=True, terminated=False),
        LaunchAccepted(r.instance),
        LaunchRejected(),
    ]
    for value in private:
        assert repr(value) == "<private launch state>"
    error = LaunchTargetChangedError("private-marker")
    assert str(error) == "target_changed"
    assert repr(error) == "LaunchTargetChangedError()"


@pytest.mark.parametrize("value", [None, {}, "private-marker", object()])
def test_invalid_request_rejected_before_ports(value: object) -> None:
    async def exercise() -> None:
        r = rig()
        request(r.session)
        with pytest.raises(ValueError, match=r"^Invalid launch state$"):
            await r.session.launch(cast("LaunchRequest", value), asyncio.Event())
        assert r.reader.calls == r.verifier.calls == r.launcher.calls == 0

    run_case(exercise())


def test_consumed_cancel_remains_latched_after_event_clear() -> None:
    async def exercise() -> None:
        r = rig()
        entered, release = asyncio.Event(), asyncio.Event()
        cancelled = asyncio.Event()

        async def hook(number: int) -> None:
            if number == FINAL_READ:
                entered.set()
                await release.wait()

        r.reader.hook = hook
        task = asyncio.create_task(r.session.launch(request(r.session), cancelled))
        await entered.wait()
        cancelled.set()
        await ready()
        cancelled.clear()
        release.set()
        result = await task
        assert result.reason == "cancelled"
        assert result.effect == "not_sent"
        await r.session.drain()
        assert r.launcher.calls == 0
        assert result.reason == "cancelled"

    run_case(exercise())


def test_admission_time_is_part_of_request_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def exercise() -> None:
        r = rig()
        req = request(r.session)
        monkeypatch.setattr(asyncio.get_running_loop(), "time", r.control)
        entered, release = asyncio.Event(), asyncio.Event()
        charged = False

        def admission_policy() -> bool:
            nonlocal charged
            if not charged:
                charged = True
                r.control.now = 3.0
            return True

        async def hook(number: int) -> None:
            entered.set()
            await release.wait()

        monkeypatch.setattr(r.control, "allowed", admission_policy)
        r.reader.hook = hook
        task = asyncio.create_task(r.session.launch(req, asyncio.Event()))
        try:
            await entered.wait()
            r.control.now = 5.0
            # Advance the scheduler, not real time, through the deadline callback.
            for _ in range(4):
                await ready()
            assert task.done(), "admission must not add another full wait budget"
            result = await task
            assert result.reason == "budget"
            assert result.effect == "not_sent"
            assert r.launcher.calls == 0
        finally:
            if not task.done():
                task.cancel()
            release.set()
            await r.session.drain()
            await task

    run_case(exercise())


def test_queued_claim_is_sealed_before_unclaimed_ack_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def case() -> None:
        r = rig()
        late: list[asyncio.Task[object]] = []

        async def unclaimed_ack(
            subject: AppSubject, permit: DispatchPermit
        ) -> LaunchAccepted:
            late.append(
                cast(
                    "asyncio.Task[object]",
                    asyncio.create_task(
                        permit.claim(
                            AppReady(
                                permit.ticket, ApplicationReading(subject.asset, None)
                            )
                        )
                    ),
                )
            )
            return LaunchAccepted(r.instance)

        monkeypatch.setattr(r.launcher, "launch", unclaimed_ack)
        result = await r.session.launch(request(r.session), asyncio.Event())
        await r.session.drain()
        assert (result.reason, result.effect) == ("unsupported", "not_sent")
        assert type(await late[0]) is DispatchDenied
        assert r.launcher.calls == r.verifier.calls == 0

    run_case(case())


def test_unavailable_seal_never_proves_not_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def case() -> None:
        r = rig()

        async def no_claim(
            subject: AppSubject, permit: DispatchPermit
        ) -> LaunchAccepted:
            return LaunchAccepted(r.instance)

        monkeypatch.setattr(r.launcher, "launch", no_claim)
        monkeypatch.setattr(
            DispatchPermit, "stop_unclaimed", lambda *_args: StopUnavailable()
        )
        result = await r.session.launch(request(r.session), asyncio.Event())
        await r.session.drain()
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert failure(r.session.prepare()).reason == "pending_review"
        assert r.launcher.calls == 0

    run_case(case())


def test_forged_stop_receipt_cannot_prove_no_dispatch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def case() -> None:
        r = rig()
        late: list[asyncio.Task[object]] = []

        async def unclaimed_ack(
            subject: AppSubject, permit: DispatchPermit
        ) -> LaunchAccepted:
            late.append(
                cast(
                    "asyncio.Task[object]",
                    asyncio.create_task(
                        permit.claim(
                            AppReady(
                                permit.ticket, ApplicationReading(subject.asset, None)
                            )
                        )
                    ),
                )
            )
            return LaunchAccepted(r.instance)

        monkeypatch.setattr(r.launcher, "launch", unclaimed_ack)
        monkeypatch.setattr(
            DispatchPermit,
            "stop_unclaimed",
            lambda self, _reason: StopReceipt(self, "STOPPED"),
        )
        result = await r.session.launch(request(r.session), asyncio.Event())
        await r.session.drain()
        await late[0]
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert failure(r.session.prepare()).reason == "pending_review"

    run_case(case())


@pytest.mark.parametrize("action", ["stop", "revoke"])
def test_explicit_owner_stop_after_claim_prevents_launch_success(
    monkeypatch: pytest.MonkeyPatch,
    action: str,
) -> None:
    async def case() -> None:
        r = rig()

        async def stopped_ack(
            subject: AppSubject, permit: DispatchPermit
        ) -> LaunchAccepted:
            assert (
                type(
                    await permit.claim(
                        AppReady(permit.ticket, ApplicationReading(subject.asset, None))
                    )
                )
                is DispatchGrant
            )
            handle = r.session.owner_control.current_request()
            assert handle is not None
            if action == "revoke":
                handle.revoke()
            else:
                handle.stop("denied")
            return LaunchAccepted(r.instance)

        monkeypatch.setattr(r.launcher, "launch", stopped_ack)
        result = await r.session.launch(request(r.session), asyncio.Event())
        assert (result.reason, result.effect, result.verified) == (
            "mismatch",
            "unknown",
            False,
        )
        assert failure(r.session.prepare()).reason == "pending_review"
        await r.session.drain()

    run_case(case())


def test_old_owner_handle_cannot_stop_new_request_or_rewrite_history() -> None:
    async def case() -> None:
        r = rig()
        first = await r.session.launch(request(r.session), asyncio.Event())
        assert first.verified
        old_handle = r.session.owner_control.current_request()
        assert old_handle is not None
        r.launcher.entered.clear()
        r.launcher.release = asyncio.Event()
        task = asyncio.create_task(
            r.session.launch(request(r.session), asyncio.Event())
        )
        await r.launcher.entered.wait()
        new_handle = r.session.owner_control.current_request()
        assert new_handle is not None
        assert new_handle is not old_handle
        old_handle.stop("denied")
        old_handle.revoke()
        r.launcher.release.set()
        second = await task
        await r.session.drain()
        assert second.verified
        assert first.reason == second.reason == "launch_confirmed"
        assert r.launcher.calls == FINAL_READ

    run_case(case())


@pytest.mark.parametrize("source", ["policy", "clock"])
@pytest.mark.parametrize("action", ["stop", "revoke", "cancel"])
def test_reentrant_source_callback_cannot_outlive_final_owner_snapshot(
    monkeypatch: pytest.MonkeyPatch,
    source: str,
    action: str,
) -> None:
    async def case() -> None:
        r = rig()
        ready, checks = False, 0

        async def verified() -> None:
            nonlocal ready
            ready = True

        def withdraw() -> None:
            nonlocal checks
            if ready:
                checks += 1
                if checks == FINAL_READ:
                    handle = r.session.owner_control.current_request()
                    assert handle is not None
                    if action == "revoke":
                        handle.revoke()
                    else:
                        handle.stop("cancelled" if action == "cancel" else "denied")

        def policy() -> bool:
            withdraw()
            return True

        def clock(_control: Control) -> float:
            withdraw()
            return r.control.now

        r.verifier.hook = verified
        if source == "policy":
            monkeypatch.setattr(r.control, "allowed", policy)
        else:
            monkeypatch.setattr(Control, "__call__", clock)
        result = await r.session.launch(request(r.session), asyncio.Event())
        await r.session.drain()
        assert checks == FINAL_READ
        assert result.reason == ("cancelled" if action == "cancel" else "mismatch")
        assert result.effect == "unknown"
        assert not result.verified

    run_case(case())


def test_task_cancel_in_final_callback_is_latched_before_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def case() -> None:
        r = rig()
        ready, checks = False, 0
        results: list[LaunchResult] = []

        async def verified() -> None:
            nonlocal ready
            ready = True

        def policy() -> bool:
            nonlocal checks
            if ready:
                checks += 1
                if checks == FINAL_READ:
                    task = asyncio.current_task()
                    assert task is not None
                    task.cancel()
            return True

        async def invoke() -> None:
            results.append(await r.session.launch(request(r.session), asyncio.Event()))

        monkeypatch.setattr(r.control, "allowed", policy)
        r.verifier.hook = verified
        task = asyncio.create_task(invoke())
        with suppress(asyncio.CancelledError):
            await task
        await r.session.drain()
        assert len(results) == 1
        assert (results[0].reason, results[0].effect) == ("cancelled", "unknown")
        assert failure(r.session.prepare()).reason == "pending_review"

    run_case(case())
