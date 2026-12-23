# Copyright 2026 Computer Use Agent contributors

"""Exercise the installed text core with local fake ports and closed output."""

import asyncio
import json
import sys
from dataclasses import dataclass, replace

from computer_use_agent.native_dispatch import (
    DispatchDenied,
    DispatchPermit,
    LoopOnlyProfile,
    TextReady,
    TextSubject,
)
from computer_use_agent.text_contracts import (
    PreparedTextPlan,
    TextApplyRequest,
    TextProposal,
)
from computer_use_agent.text_execution import TextObservation, TextSession
from computer_use_agent.text_ports import (
    ApprovalRequest,
    TextGrant,
    TextIdentity,
    TextReading,
    TextTargetInfo,
)

_CANCEL_WRITES = 2
_FINAL_WRITES = 3


@dataclass
class State:
    """Keep synthetic content private to this process."""

    identity: TextIdentity
    info: TextTargetInfo
    text: str = "synthetic baseline"
    neighbor: str = "synthetic neighbor"
    writes: int = 0
    checks: int = 0
    acknowledgements_only: bool = False
    release: asyncio.Event | None = None
    entered: asyncio.Event | None = None


class Probe:
    def __init__(self, state: State) -> None:
        self.state = state

    async def inspect(self) -> TextTargetInfo:
        return self.state.info


class Reader:
    def __init__(self, state: State) -> None:
        self.state = state

    async def read(self, identity: TextIdentity) -> TextReading:
        assert identity is self.state.identity
        return TextReading(self.state.info, self.state.text)


class Verifier:
    def __init__(self, state: State) -> None:
        self.state = state

    async def read(self, identity: TextIdentity) -> TextReading:
        assert identity is self.state.identity
        self.state.checks += 1
        return TextReading(self.state.info, self.state.text)


class Writer:
    def __init__(self, state: State) -> None:
        self.state = state

    async def write(
        self, subject: TextSubject, permit: DispatchPermit
    ) -> bool | DispatchDenied:
        claimed = await permit.claim(
            TextReady(
                permit.ticket,
                self.state.info,
                TextReading(self.state.info, self.state.text),
            )
        )
        if type(claimed) is DispatchDenied:
            return claimed
        identity, desired_text = subject.identity, subject.desired
        assert identity is self.state.identity
        self.state.writes += 1
        if self.state.entered is not None:
            self.state.entered.set()
        if self.state.release is not None:
            await self.state.release.wait()
        if not self.state.acknowledgements_only:
            self.state.text = desired_text
        return True


class Approval:
    async def request(self, request: ApprovalRequest) -> TextGrant:
        # Matching values bind the decision; a copied wrapper is equivalent.
        return TextGrant(replace(request))

    def valid(self, grant: TextGrant) -> bool:
        return True


class Control:
    def allowed(self) -> bool:
        return True

    def __call__(self) -> float:
        return 0.0


async def prepare(session: TextSession, desired: str) -> TextApplyRequest:
    observation = await session.observe(asyncio.Event())
    assert type(observation) is TextObservation
    assert set(observation.to_dict()) == {"snapshot_id", "element_id", "role", "ttl_ms"}
    receipt = await session.prepare(
        TextProposal(observation.snapshot_id, observation.element_id, desired),
        asyncio.Event(),
    )
    assert type(receipt) is PreparedTextPlan
    assert set(receipt.to_dict()) == {"plan_id", "ttl_ms"}
    return TextApplyRequest(receipt.plan_id)


async def cancelled_write(session: TextSession, state: State, desired: str) -> str:
    state.entered, state.release = asyncio.Event(), asyncio.Event()
    cancellation = asyncio.Event()
    request = await prepare(session, desired)
    running = asyncio.create_task(session.apply(request, cancellation))
    try:
        await state.entered.wait()
        cancellation.set()
        cancelled = await running
        assert cancelled.effect == "unknown"
        assert not cancelled.verified
        blocked = await session.apply(request, asyncio.Event())
        assert blocked.reason == "pending_review"
        assert state.writes == _CANCEL_WRITES
    finally:
        state.release.set()
        await session.drain()
    assert cancelled.reason == "cancelled"
    assert cancelled.effect == "unknown"
    state.release = None
    return cancelled.reason


async def exercise() -> dict[str, object]:
    identity = TextIdentity()
    info = TextTargetInfo(
        identity,
        "text_area",
        enabled=True,
        writable=True,
        protected=False,
        supported=True,
    )
    state = State(identity, info)
    control = Control()
    session = TextSession(
        identity,
        probe=Probe(state),
        reader=Reader(state),
        verifier=Verifier(state),
        writer=Writer(state),
        approval=Approval(),
        policy=control,
        clock=control,
        dispatch_profile=LoopOnlyProfile(),
    )
    desired = " \r\n\x00e\u0301🦊 "
    reasons: list[str] = []
    first = await session.apply(await prepare(session, desired), asyncio.Event())
    assert first.verified
    assert state.text == desired
    assert state.writes == 1
    reasons.append(first.reason)

    unchanged = await session.apply(await prepare(session, desired), asyncio.Event())
    assert unchanged.verified
    assert state.writes == 1
    reasons.append(unchanged.reason)

    changed_request = await prepare(session, "new synthetic text")
    state.text = "new synthetic text"
    changed = await session.apply(changed_request, asyncio.Event())
    assert changed.effect == "not_sent"
    assert state.writes == 1
    reasons.append(changed.reason)

    reasons.append(await cancelled_write(session, state, desired))

    # A third current value permits fresh preparation, never old-result success.
    state.text = "independently observed third value"
    request = await prepare(session, desired)
    state.acknowledgements_only = True
    uncertain = await session.apply(request, asyncio.Event())
    assert not uncertain.verified
    assert uncertain.effect == "unknown"
    reasons.append(uncertain.reason)
    blocked = await session.apply(request, asyncio.Event())
    assert blocked.reason == "pending_review"
    assert state.writes == _FINAL_WRITES
    observed = await session.observe(asyncio.Event())
    assert type(observed) is TextObservation
    assert uncertain.reason == "mismatch"
    assert uncertain.effect == "unknown"
    replay = await session.apply(request, asyncio.Event())
    assert replay.reason == "stale"
    assert state.writes == _FINAL_WRITES
    await session.drain()
    return {
        "reasons": reasons,
        "writes": state.writes,
        "verifications": state.checks,
        "neighbor_unchanged": state.neighbor == "synthetic neighbor",
    }


async def main() -> None:
    async with asyncio.timeout(10):
        result = await exercise()
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception:  # noqa: BLE001
        # A failed owned fixture must emit a closed diagnostic, never raw content.
        sys.stderr.write("text_execution_fixture_failed\n")
        raise SystemExit(1) from None
