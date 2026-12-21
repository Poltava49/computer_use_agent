# Copyright 2026 Computer Use Agent contributors

import asyncio

import pytest

import computer_use_agent.execution as module
from computer_use_agent.contracts import SetCheckedRequest
from computer_use_agent.execution import Reading, Session


class Window:
    def __init__(self) -> None:
        self.value = False
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.writes = 0

    def allowed(self) -> bool:
        return True

    async def read(self) -> Reading:
        return Reading("window", self.value)

    async def write(self, identity: str, *, desired: bool) -> bool:
        self.writes += 1
        self.started.set()
        await self.release.wait()
        self.value = desired
        return True


async def request(s: Session) -> SetCheckedRequest:
    obs = await s.observe()
    return SetCheckedRequest.from_dict(
        {
            "snapshot_id": obs["snapshot_id"],
            "element_id": obs["element_id"],
            "desired": True,
        }
    )


def test_cancelled_write_cannot_be_repeated() -> None:
    async def exercise() -> None:
        w = Window()
        s = Session(w, w, w, w, lambda: 0.0)
        first = await request(s)
        cancel = asyncio.Event()
        job = asyncio.create_task(s.set_checked(first, cancel))
        await w.started.wait()
        assert (await s.set_checked(first, asyncio.Event())).reason == "busy"
        cancel.set()
        result = await job
        assert result.reason == "cancelled"
        assert result.effect == "unknown"
        second = await request(s)
        assert (await s.set_checked(second, asyncio.Event())).reason == "pending_review"
        w.release.set()
        await asyncio.sleep(0)
        third = await request(s)
        assert (await s.set_checked(third, asyncio.Event())).reason == "already_set"
        assert w.writes == 1
        assert result.reason == "cancelled"

    asyncio.run(exercise())


def test_cancel_task_keeps_unknown() -> None:
    async def exercise() -> None:
        w = Window()
        s = Session(w, w, w, w, lambda: 0.0)
        job = asyncio.create_task(s.set_checked(await request(s), asyncio.Event()))
        await w.started.wait()
        job.cancel()
        result = await job
        assert result.reason == "cancelled"
        assert result.effect == "unknown"
        w.release.set()
        await asyncio.sleep(0)
        assert (
            await s.set_checked(await request(s), asyncio.Event())
        ).reason == "already_set"

    asyncio.run(exercise())


def test_timeout_preserves_live_write(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_DEADLINE", 0.01)

    async def exercise() -> None:
        w = Window()
        s = Session(w, w, w, w, lambda: 0.0)
        result = await s.set_checked(await request(s), asyncio.Event())
        assert result.reason == "timeout"
        assert result.effect == "unknown"
        assert (
            await s.set_checked(await request(s), asyncio.Event())
        ).reason == "pending_review"
        w.release.set()
        await asyncio.sleep(0)
        await s.observe()

    asyncio.run(exercise())


def test_verifier_timeout_and_bounded_observation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(module, "_DEADLINE", 0.01)

    async def exercise() -> None:
        w = Window()
        w.release.set()

        class Verifier:
            async def read(self) -> Reading:
                await asyncio.Event().wait()
                return Reading(identity="window", checked=True)

        s = Session(w, Verifier(), w, w, lambda: 0.0)
        job = asyncio.create_task(s.set_checked(await request(s), asyncio.Event()))
        await w.started.wait()
        observed = asyncio.create_task(s.observe())
        result = await job
        assert result.to_dict() == {
            "status": "unverified",
            "verified": False,
            "effect": "unknown",
            "reason": "timeout",
        }
        assert await observed == {"reason": "timeout"}
        assert w.writes == 1

    asyncio.run(exercise())


def test_invalid_acknowledgement() -> None:
    async def exercise() -> None:
        class BadWriter:
            async def write(self, identity: str, *, desired: bool) -> bool:
                return object()  # type: ignore[return-value]

        w = Window()
        s = Session(w, w, BadWriter(), w, lambda: 0.0)
        result = await s.set_checked(await request(s), asyncio.Event())
        assert result.to_dict() == {
            "status": "unverified",
            "verified": False,
            "effect": "unknown",
            "reason": "mismatch",
        }

    asyncio.run(exercise())
