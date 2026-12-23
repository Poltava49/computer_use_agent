# Copyright 2026 Computer Use Agent contributors
"""Accepted cancellation wins over expected failures after a submitted write."""

import asyncio

import pytest

from computer_use_agent.contracts import SetCheckedRequest
from computer_use_agent.execution import Reading, Session


class Window:
    def __init__(self) -> None:
        self.value = False
        self.writes = 0

    def allowed(self) -> bool:
        return True

    async def read(self) -> Reading:
        return Reading("owned", self.value)

    async def write(self, identity: str, *, desired: bool) -> bool:
        assert identity == "owned"
        self.writes += 1
        self.value = desired
        return True


class Verifier:
    def __init__(self, window: Window, error: str) -> None:
        self.window, self.error = window, error
        self.entered, self.release = asyncio.Event(), asyncio.Event()
        self.mode = "error"

    async def read(self) -> Reading:
        if self.mode == "error":
            self.entered.set()
            await self.release.wait()
            if self.error == "timeout":
                raise TimeoutError
            raise OSError
        identity = "foreign" if self.mode == "foreign" else "owned"
        return Reading(identity, self.window.value)


async def request(session: Session, *, desired: bool) -> SetCheckedRequest:
    value = await session.observe()
    return SetCheckedRequest.from_dict(
        {key: value[key] for key in ("snapshot_id", "element_id")}
        | {"desired": desired}
    )


@pytest.mark.parametrize("error", ["timeout", "oserror"])
@pytest.mark.parametrize("cancel", [False, True])
def test_verifier_error_respects_cancellation_and_keeps_pending(
    error: str, *, cancel: bool
) -> None:
    async def run() -> None:
        window = Window()
        verifier = Verifier(window, error)
        session = Session(window, verifier, window, window, lambda: 0.0)
        cancellation = asyncio.Event()
        job = asyncio.create_task(
            session.set_checked(await request(session, desired=True), cancellation)
        )
        try:
            async with asyncio.timeout(2):
                await verifier.entered.wait()
                assert window.writes == 1
                if cancel:
                    cancellation.set()
                verifier.release.set()
                result = await job
            reason = (
                "cancelled"
                if cancel
                else "timeout"
                if error == "timeout"
                else "mismatch"
            )
            expected = {
                "status": "cancelled" if cancel else "unverified",
                "verified": False,
                "effect": "unknown",
                "reason": reason,
            }
            assert result.to_dict() == expected
            assert window.writes == 1
            verifier.mode = "foreign"
            blocked = await session.set_checked(
                await request(session, desired=False), asyncio.Event()
            )
            assert blocked.to_dict() == {
                "status": "failed",
                "verified": False,
                "effect": "not_sent",
                "reason": "pending_review",
            }
            assert window.writes == 1
            verifier.mode = "owned"
            confirmed = await session.set_checked(
                await request(session, desired=True), asyncio.Event()
            )
            assert confirmed.to_dict() == {
                "status": "completed",
                "verified": True,
                "effect": "not_sent",
                "reason": "already_set",
            }
            assert window.writes == 1
            assert result.to_dict() == expected
        finally:
            verifier.release.set()
            if not job.done():
                job.cancel()
            await asyncio.gather(job, return_exceptions=True)

    asyncio.run(run())
