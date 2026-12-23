# Copyright 2026 Computer Use Agent contributors
"""Deterministic admission and reconciliation changes across awaited reads."""

import asyncio
from collections.abc import Awaitable

import pytest

from computer_use_agent.contracts import SetCheckedRequest
from computer_use_agent.execution import Reading, Session

_WATCHDOG = 3.0
_SECOND_WRITE = 2


async def bounded(operation: Awaitable[None]) -> None:
    async with asyncio.timeout(_WATCHDOG):
        await operation


class Window:
    def __init__(self) -> None:
        self.identity = "target"
        self.value = False
        self.permission = True
        self.reads = self.writes = 0
        self.gate = False
        self.entered, self.release = asyncio.Event(), asyncio.Event()

    def allowed(self) -> bool:
        return self.permission

    async def read(self) -> Reading:
        self.reads += 1
        if self.gate:
            self.entered.set()
            await self.release.wait()
        return Reading(self.identity, self.value)

    async def write(self, identity: str, *, desired: bool) -> bool:
        assert identity == self.identity
        self.writes += 1
        self.value = desired
        return True


class Verifier:
    def __init__(self, window: Window) -> None:
        self.window, self.mode = window, "initial_mismatch"

    async def read(self) -> Reading | None:
        if self.mode == "error":
            message = "SECRET verifier"
            raise OSError(message)
        if self.mode == "unsupported":
            return None
        if self.mode == "foreign":
            return Reading("other", self.window.value)
        return Reading(
            "target", False if self.mode == "initial_mismatch" else self.window.value
        )


def request(observation: dict[str, object], *, desired: bool) -> SetCheckedRequest:
    return SetCheckedRequest.from_dict(
        {key: observation[key] for key in ("snapshot_id", "element_id")}
        | {"desired": desired}
    )


@pytest.mark.parametrize("change", ["cancelled", "denied", "target_changed"])
def test_gated_preflight_rechecks_before_any_dispatch(change: str) -> None:
    async def run() -> None:
        window = Window()
        session = Session(window, window, window, window, lambda: 0.0)
        action = request(await session.observe(), desired=True)
        cancel = asyncio.Event()
        window.gate = True
        pending = asyncio.create_task(session.set_checked(action, cancel))
        try:
            await window.entered.wait()
            assert window.writes == 0
            if change == "cancelled":
                cancel.set()
            elif change == "denied":
                window.permission = False
            else:
                window.identity = "replacement"
            window.release.set()
            result = await pending
            assert result.to_dict() == {
                "status": "cancelled" if change == "cancelled" else "failed",
                "verified": False,
                "effect": "not_sent",
                "reason": change,
            }
            assert window.writes == 0
            window.permission = True
            assert (await session.set_checked(action, cancel)).reason == "stale"
            assert window.writes == 0
        finally:
            window.release.set()
            await asyncio.gather(pending, return_exceptions=True)

    asyncio.run(bounded(run()))


@pytest.mark.parametrize("fault", ["foreign", "unsupported", "error"])
def test_completed_writer_requires_owned_independent_reconciliation(fault: str) -> None:
    async def run() -> None:
        window = Window()
        verifier = Verifier(window)
        session = Session(window, verifier, window, window, lambda: 0.0)
        first = await session.set_checked(
            request(await session.observe(), desired=True), asyncio.Event()
        )
        assert first.to_dict() == {
            "status": "unverified",
            "verified": False,
            "effect": "unknown",
            "reason": "mismatch",
        }
        assert window.writes == 1
        assert window.value is True
        verifier.mode = fault
        observed = await session.observe()
        if fault == "error":
            assert observed == {"reason": "unsupported"}
            # Get a current reference while continuing to deny reconciliation.
            verifier.mode = "foreign"
            observed = await session.observe()
        blocked = await session.set_checked(
            request(observed, desired=False), asyncio.Event()
        )
        assert blocked.to_dict() == {
            "status": "failed",
            "verified": False,
            "effect": "not_sent",
            "reason": "pending_review",
        }
        assert window.writes == 1
        assert window.value is True
        verifier.mode = "owned"
        observed = await session.observe()
        assert window.writes == 1
        assert first.effect == "unknown"
        assert first.reason == "mismatch"
        second = await session.set_checked(
            request(observed, desired=False), asyncio.Event()
        )
        assert second.to_dict() == {
            "status": "completed",
            "verified": True,
            "effect": "applied",
            "reason": "confirmed",
        }
        assert window.writes == _SECOND_WRITE
        assert window.value is False
        assert first.effect == "unknown"
        assert first.reason == "mismatch"

    asyncio.run(bounded(run()))
