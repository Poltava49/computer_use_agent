# Copyright 2026 Computer Use Agent contributors

"""Check isolated import, synthetic permit integration and the owned OS clock."""

from __future__ import annotations

import asyncio
import importlib
import json
import math
import sys
import threading
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from computer_use_agent.macos_native_clock import MacOSClockBinding

SCALE = 1_000_000_000
DEADLINE = 5 * SCALE
WAIT = 2.0


class Source:
    def __init__(self) -> None:
        self.value = 0

    def __call__(self) -> int:
        return self.value


class Policy:
    def __init__(self) -> None:
        self.thread = threading.current_thread()

    def allowed(self) -> bool:
        assert threading.current_thread() is self.thread
        return True


def import_probe() -> dict[str, bool]:
    def forbidden(*_args: object) -> object:
        message = "clock import performed a read"
        raise AssertionError(message)

    time.monotonic_ns = forbidden  # type: ignore[assignment]
    time.monotonic = forbidden  # type: ignore[assignment]
    time.get_clock_info = forbidden  # type: ignore[assignment]
    importlib.import_module("computer_use_agent.macos_native_clock")
    assert not any(name in sys.modules for name in ("AppKit", "Quartz", "objc"))
    return {"lazy_import": True}


async def permit_probe(binding: MacOSClockBinding, source: Source) -> None:
    # Local imports keep the independent import probe ahead of product imports.
    from computer_use_agent.application_launch import (  # noqa: PLC0415
        ApplicationReading,
        AssetIdentity,
    )
    from computer_use_agent.native_dispatch import (  # noqa: PLC0415
        AppAuthoritySource,
        AppReady,
        AppSubject,
        DispatchDenied,
        DispatchGrant,
        LoopOwnedAuthority,
        NativeInstant,
        StopSource,
    )

    loop = asyncio.get_running_loop()
    authority = LoopOwnedAuthority(
        AppAuthoritySource(loop, Policy(), binding.clock), binding.profile
    )
    subject, stop = AppSubject(AssetIdentity(), object()), StopSource(None)
    lease = authority.owner.mint_app_lease(subject)
    before = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
    source.value = DEADLINE - 1

    def native() -> None:
        now = binding.profile.bridge.native_now()
        assert isinstance(now, NativeInstant)
        grant = asyncio.run_coroutine_threadsafe(
            before.claim(
                AppReady(before.ticket, ApplicationReading(subject.asset, None))
            ),
            loop,
        ).result(timeout=WAIT)
        assert isinstance(grant, DispatchGrant)
        status = before.native_status(grant)
        assert status.deadlines is not None
        assert status.deadlines.request.ticks == DEADLINE
        assert now.ticks < status.deadlines.request.ticks

    await asyncio.to_thread(native)
    after = authority.owner.mint_permit(subject, lease, 5.0, 10.0, stop)
    source.value = DEADLINE
    denied = await after.claim(
        AppReady(after.ticket, ApplicationReading(subject.asset, None))
    )
    assert isinstance(denied, DispatchDenied)
    assert denied.reason == "budget"
    await stop.close()


def own_clock_probe() -> bool:
    from computer_use_agent.macos_native_clock import (  # noqa: PLC0415
        MacOSClockBinding,
        create_macos_clock_profile,
    )
    from computer_use_agent.native_dispatch import DomainUnavailable, NativeInstant  # noqa: PLC0415

    binding = create_macos_clock_profile()
    if sys.platform != "darwin" or sys.implementation.name != "cpython":
        assert isinstance(binding, DomainUnavailable)
        return False
    assert isinstance(binding, MacOSClockBinding)
    left = time.monotonic_ns()
    seconds = binding.clock()
    right = time.monotonic_ns()
    numerator, denominator = seconds.as_integer_ratio()
    assert numerator * SCALE <= right * denominator
    up_numerator, up_denominator = math.nextafter(seconds, math.inf).as_integer_ratio()
    assert up_numerator * SCALE > left * up_denominator
    now = binding.profile.bridge.native_now()
    assert isinstance(now, NativeInstant)
    assert now.ticks >= right
    assert now.domain_token is binding.profile.domain_token
    assert now.epoch_token is binding.profile.epoch_token
    return True


def main() -> None:
    if sys.argv[1:] == ["import"]:
        sys.stdout.write(json.dumps(import_probe()) + "\n")
        return
    from computer_use_agent.macos_native_clock import (  # noqa: PLC0415
        MacOSClockBinding,
        _bind_source,
    )

    source = Source()
    binding = _bind_source(source)
    assert isinstance(binding, MacOSClockBinding)
    asyncio.run(permit_probe(binding, source))
    supported = own_clock_probe()
    sys.stdout.write(
        json.dumps({"synthetic_permit_boundary": True, "own_clock": supported}) + "\n"
    )


if __name__ == "__main__":
    main()
