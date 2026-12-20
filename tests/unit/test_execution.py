# Copyright 2026 Computer Use Agent contributors

import asyncio
from typing import TYPE_CHECKING

import pytest

from computer_use_agent.contracts import SetCheckedRequest
from computer_use_agent.execution import Reading, Session

if TYPE_CHECKING:
    from collections.abc import Callable


class Adapter:
    def __init__(self) -> None:
        self.value = False
        self.identity = "target"
        self.permission = True
        self.now = 0.0
        self.count = 0
        self.ack = True
        self.apply = True
        self.supported = True
        self.hook: Callable[[], None] = lambda: None

    def allowed(self) -> bool:
        return self.permission

    def __call__(self) -> float:
        return self.now

    async def read(self) -> Reading | None:
        self.hook()
        return Reading(self.identity, self.value) if self.supported else None

    async def write(self, identity: str, *, desired: bool) -> bool:
        self.count += 1
        if self.apply and identity == self.identity and self.ack:
            self.value = desired
        return self.ack


def test_outcomes() -> None:
    async def exercise() -> None:
        adapter = Adapter()
        session = Session(adapter, adapter, adapter, adapter, adapter)

        async def request() -> SetCheckedRequest:
            observation = await session.observe()
            return SetCheckedRequest.from_dict(
                {k: observation[k] for k in ("snapshot_id", "element_id")}
                | {"desired": True}
            )

        first = await request()
        result = await session.set_checked(first, asyncio.Event())
        assert result.reason == "confirmed"
        assert result.verified
        assert (await session.set_checked(first, asyncio.Event())).reason == "stale"
        assert (
            await session.set_checked(await request(), asyncio.Event())
        ).reason == "already_set"
        assert adapter.count == 1
        adapter.permission = False
        assert await session.observe() == {"reason": "denied"}
        assert (await session.set_checked(first, asyncio.Event())).reason == "denied"

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "scenario",
    [
        "stale",
        "target_changed",
        "cancelled",
        "budget",
        "rejected",
        "mismatch",
        "unsupported",
    ],
)
def test_refusals(scenario: str) -> None:
    async def exercise() -> None:
        a = Adapter()
        s = Session(a, a, a, a, a)
        obs = await s.observe()
        req = SetCheckedRequest.from_dict(
            {
                "snapshot_id": obs["snapshot_id"],
                "element_id": obs["element_id"],
                "desired": True,
            }
        )
        cancel = asyncio.Event()
        if scenario == "stale":
            a.now = 10.0
        elif scenario == "target_changed":
            a.identity = "other"
        elif scenario == "cancelled":
            cancel.set()
        elif scenario == "budget":
            a.hook = lambda: setattr(a, "now", a.now + 5.0)
        elif scenario == "rejected":
            a.ack = False
        elif scenario == "mismatch":
            a.apply = False
        elif scenario == "unsupported":
            a.supported = False
        r = await s.set_checked(req, cancel)
        assert r.reason == scenario
        assert not r.verified
        assert a.count == int(scenario in {"rejected", "mismatch"})

    asyncio.run(exercise())
