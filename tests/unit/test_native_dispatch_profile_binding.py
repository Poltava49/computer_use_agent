# Copyright 2026 Computer Use Agent contributors

"""Bind recognized native tokens once, independently of converter consistency."""

import asyncio

import pytest

from computer_use_agent.application_launch import ApplicationReading, AssetIdentity
from computer_use_agent.native_dispatch import (
    AppAuthoritySource,
    AppReady,
    AppSubject,
    DispatchDenied,
    DispatchGrant,
    LoopOwnedAuthority,
    NativeDeadlines,
    NativeInstant,
    NativeProfile,
    StopSource,
)

_ERROR = "^Invalid dispatch contract$"
_DEFAULT = object()
_TICKS = 1000


class OwnerSource:
    def __call__(self) -> float:
        return 0.0

    def allowed(self) -> bool:
        return True


class KnownBridge:
    """Keep recognized refs separate from the pair returned by both operations."""

    def __init__(
        self,
        clock: OwnerSource,
        domain: object = _DEFAULT,
        epoch: object = _DEFAULT,
    ) -> None:
        self.bound_owner_clock = clock
        self._domain = object() if domain is _DEFAULT else domain
        self._epoch = object() if epoch is _DEFAULT else epoch
        self.return_domain, self.return_epoch = self._domain, self._epoch
        self.domain_reads = self.epoch_reads = 0

    @property
    def recognized_domain_token(self) -> object:
        self.domain_reads += 1
        return self._domain

    @property
    def recognized_epoch_token(self) -> object:
        self.epoch_reads += 1
        return self._epoch

    def translate_owner_deadlines(
        self, deadline: float, expiry: float
    ) -> NativeDeadlines:
        return NativeDeadlines(
            NativeInstant(
                self.return_domain, self.return_epoch, int(deadline * _TICKS)
            ),
            NativeInstant(self.return_domain, self.return_epoch, int(expiry * _TICKS)),
        )

    def native_now(self) -> NativeInstant:
        return NativeInstant(self.return_domain, self.return_epoch, 0)

    def mutate_recognized_pair(self) -> None:
        self._domain, self._epoch = object(), object()
        self.return_domain, self.return_epoch = self._domain, self._epoch


async def claim(
    clock: OwnerSource,
    bridge: KnownBridge,
    profile: NativeProfile,
    expected_reads: int,
) -> DispatchDenied | DispatchGrant:
    authority = LoopOwnedAuthority(
        AppAuthoritySource(asyncio.get_running_loop(), clock, clock), profile
    )
    subject = AppSubject(AssetIdentity(), object())
    stop = StopSource(None)
    try:
        permit = authority.owner.mint_permit(
            subject, authority.owner.mint_app_lease(subject), 5.0, 10.0, stop
        )
        result = await permit.claim(
            AppReady(permit.ticket, ApplicationReading(subject.asset, None))
        )
        assert permit.claimed is (type(result) is DispatchGrant)
        if type(result) is DispatchGrant:
            assert permit.native_status(result).deadlines is result.deadlines
        else:
            assert type(result) is DispatchDenied
            assert permit.accepts_denial(result)
            assert result.reason == "unsupported"
            assert not permit.claimed
        # Claim must use the profile's captured refs, not read live properties again.
        assert (bridge.domain_reads, bridge.epoch_reads) == (
            expected_reads,
            expected_reads,
        )
        return result
    finally:
        await stop.close()


def run(
    clock: OwnerSource,
    bridge: KnownBridge,
    profile: NativeProfile,
    expected_reads: int = 1,
) -> DispatchDenied | DispatchGrant:
    async def bounded() -> DispatchDenied | DispatchGrant:
        async with asyncio.timeout(3):
            return await claim(clock, bridge, profile, expected_reads)

    return asyncio.run(bounded())


def test_recognized_pair_is_captured_once_and_valid_claim_succeeds() -> None:
    clock = OwnerSource()
    bridge = KnownBridge(clock)
    profile = NativeProfile(bridge)
    assert (bridge.domain_reads, bridge.epoch_reads) == (1, 1)
    assert type(run(clock, bridge, profile)) is DispatchGrant


@pytest.mark.parametrize("foreign", ["domain", "epoch", "both"])
def test_consistent_unknown_pair_does_not_claim(foreign: str) -> None:
    clock = OwnerSource()
    bridge = KnownBridge(clock)
    profile = NativeProfile(bridge)
    if foreign in {"domain", "both"}:
        bridge.return_domain = object()
    if foreign in {"epoch", "both"}:
        bridge.return_epoch = object()
    # Now and BOTH deadlines agree with each other, but not with the bound profile.
    assert type(run(clock, bridge, profile)) is DispatchDenied


def test_mutating_bridge_recognized_pair_cannot_rebind_existing_profile() -> None:
    clock = OwnerSource()
    bridge = KnownBridge(clock)
    profile = NativeProfile(bridge)
    bridge.mutate_recognized_pair()
    assert type(run(clock, bridge, profile)) is DispatchDenied
    # A new explicit bind is the only supported way to use the new epoch.
    rebound = NativeProfile(bridge)
    assert (bridge.domain_reads, bridge.epoch_reads) == (2, 2)
    assert type(run(clock, bridge, rebound, expected_reads=2)) is DispatchGrant


class TokenSubclass:
    __slots__ = ()


@pytest.mark.parametrize("value", [None, True, 1, "private-token", TokenSubclass()])
@pytest.mark.parametrize("field", ["domain", "epoch"])
def test_recognized_tokens_require_exact_object(value: object, field: str) -> None:
    clock = OwnerSource()
    bridge = KnownBridge(clock, **{field: value})
    with pytest.raises(ValueError, match=_ERROR):
        NativeProfile(bridge)


def test_constructor_cannot_override_captured_tokens() -> None:
    bridge = KnownBridge(OwnerSource())
    with pytest.raises(ValueError, match=_ERROR):
        NativeProfile(bridge, object(), object())
    for fields in (
        {"recognized_domain_token": object(), "recognized_epoch_token": object()},
        {"domain_token": object(), "epoch_token": object()},
    ):
        # Runtime shape is deliberately malformed; no captured-token input is public.
        with pytest.raises(ValueError, match=_ERROR):
            NativeProfile(bridge, **fields)
