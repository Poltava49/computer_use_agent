# Copyright 2026 Computer Use Agent contributors

import asyncio
import threading
from typing import TYPE_CHECKING

import pytest

from computer_use_agent.contracts import SetCheckedRequest
from computer_use_agent.execution import TargetChangedError
from computer_use_agent.selected_checkbox import (
    SelectedCheckboxSelection,
    SelectedCheckboxSession,
)

if TYPE_CHECKING:
    from collections.abc import Callable


class Native:
    def __init__(self) -> None:
        self.trust = True
        self.match = True
        self.changed = False
        self.value: object = False
        self.writable = True
        self.writes = 0
        self.closes = 0
        self.fail_after = False
        self.before_set: Callable[[], None] = lambda: None

    def trusted(self) -> bool:
        return self.trust

    def matches(self) -> bool:
        if self.changed:
            raise TargetChangedError
        return self.match

    def read_value(self) -> object:
        return self.value

    def settable(self) -> bool:
        return self.writable

    def set_value(self, *, desired: bool) -> None:
        self.before_set()
        self.writes += 1
        self.value = desired
        if self.fail_after:
            raise TargetChangedError

    def close(self) -> None:
        self.closes += 1


async def request(adapter: SelectedCheckboxSession) -> SetCheckedRequest:
    observation = await adapter.session.observe()
    return SetCheckedRequest.from_dict(
        {key: observation[key] for key in ("snapshot_id", "element_id")}
        | {"desired": True}
    )


def test_confirmed_and_already_set_with_independent_ports() -> None:
    async def run() -> None:
        native = Native()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        assert adapter.reader is not adapter.verifier
        result = await adapter.session.set_checked(
            await request(adapter), asyncio.Event()
        )
        assert (result.reason, result.effect) == ("confirmed", "applied")
        result = await adapter.session.set_checked(
            await request(adapter), asyncio.Event()
        )
        assert (result.reason, result.effect) == ("already_set", "not_sent")
        assert native.writes == 1
        await adapter.close()
        await adapter.close()
        assert native.closes == 1
        assert await adapter.session.observe() == {"reason": "denied"}

    asyncio.run(run())


def test_changed_target_before_and_after_pending() -> None:
    async def run() -> None:
        native = Native()
        adapter = SelectedCheckboxSession(
            SelectedCheckboxSelection(native, consent=True)
        )
        req = await request(adapter)
        native.changed = True
        result = await adapter.session.set_checked(req, asyncio.Event())
        assert (result.reason, result.effect) == ("target_changed", "not_sent")
        assert native.writes == 0
        native.changed = False
        assert await adapter.session.observe() == {"reason": "denied"}
        await adapter.close()
        native = Native()
        adapter = SelectedCheckboxSession(
            SelectedCheckboxSelection(native, consent=True)
        )
        req = await request(adapter)
        native.fail_after = True
        result = await adapter.session.set_checked(req, asyncio.Event())
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert native.writes == 1
        await adapter.close()

    asyncio.run(run())


def test_observe_changed_and_consent_revocation() -> None:
    async def run() -> None:
        native = Native()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        native.changed = True
        assert await adapter.session.observe() == {"reason": "target_changed"}
        assert not selected.allowed()
        await adapter.close()
        native = Native()
        selected = SelectedCheckboxSelection(native, consent=False)
        adapter = SelectedCheckboxSession(selected)
        assert await adapter.session.observe() == {"reason": "denied"}
        await adapter.close()
        native = Native()
        selected = SelectedCheckboxSelection(native, consent=True)
        native.trust = False
        assert not selected.allowed()
        await SelectedCheckboxSession(selected).close()

    asyncio.run(run())


@pytest.mark.parametrize("value", [None, 0, 1, 1.0, "true"])
def test_unsupported_values(value: object) -> None:
    async def run() -> None:
        native = Native()
        native.value = value
        adapter = SelectedCheckboxSession(
            SelectedCheckboxSelection(native, consent=True)
        )
        assert await adapter.session.observe() == {"reason": "unsupported"}
        assert native.writes == 0
        await adapter.close()

    asyncio.run(run())


def test_writer_refuses_foreign_disabled_and_readonly() -> None:
    async def run() -> None:
        native = Native()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        assert not await adapter.writer.write("foreign", desired=True)
        native.match = False
        assert await adapter.reader.read() is None
        assert selected.allowed()
        assert not await adapter.writer.write(selected.identity, desired=True)
        native.match = True
        native.writable = False
        assert not await adapter.writer.write(selected.identity, desired=True)
        assert native.writes == 0
        await adapter.close()

    asyncio.run(run())


def test_retained_writer_and_repeated_cancelled_close() -> None:
    async def run() -> None:
        native = Native()
        entered, release = threading.Event(), threading.Event()

        def block() -> None:
            entered.set()
            release.wait()

        native.before_set = block
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        task = asyncio.create_task(
            adapter.writer.write(selected.identity, desired=True)
        )
        await asyncio.to_thread(entered.wait)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        assert await adapter.reader.read() is None
        cleanup = asyncio.create_task(adapter.close())
        await asyncio.sleep(0)
        cleanup.cancel()
        await asyncio.sleep(0)
        cleanup.cancel()
        assert not selected.allowed()
        assert native.closes == 0
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(asyncio.CancelledError):
            await cleanup
        assert native.closes == 1
        assert native.writes == 1
        await adapter.close()
        assert native.closes == 1

    asyncio.run(run())


def test_generic_native_error_keeps_existing_outcomes() -> None:
    class FailingNative(Native):
        def read_value(self) -> object:
            if self.fail_after:
                raise OSError
            return super().read_value()

        def set_value(self, *, desired: bool) -> None:
            super().set_value(desired=desired)
            raise OSError

    async def run() -> None:
        native = FailingNative()
        adapter = SelectedCheckboxSession(
            SelectedCheckboxSelection(native, consent=True)
        )
        req = await request(adapter)
        native.fail_after = True
        result = await adapter.session.set_checked(req, asyncio.Event())
        assert (result.reason, result.effect) == ("unsupported", "not_sent")
        native.fail_after = False
        result = await adapter.session.set_checked(
            await request(adapter), asyncio.Event()
        )
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert native.writes == 1
        await adapter.close()

    asyncio.run(run())


def test_settable_identity_loss_revokes_and_never_writes() -> None:
    class LostNative(Native):
        def settable(self) -> bool:
            raise TargetChangedError

    async def run() -> None:
        native = LostNative()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        with pytest.raises(TargetChangedError):
            await adapter.writer.write(selected.identity, desired=True)
        assert not selected.allowed()
        assert native.writes == 0
        await adapter.close()

    asyncio.run(run())


def test_unexpected_error_after_effect_is_safe_and_requires_fresh_review() -> None:
    class UnexpectedNative(Native):
        def set_value(self, *, desired: bool) -> None:
            super().set_value(desired=desired)
            message = "SECRET"
            raise RuntimeError(message)

    async def run() -> None:
        native = UnexpectedNative()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        req = await request(adapter)
        result = await adapter.session.set_checked(req, asyncio.Event())
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert "SECRET" not in str(result.to_dict())
        assert native.writes == 1
        assert (
            await adapter.session.set_checked(req, asyncio.Event())
        ).reason == "stale"
        fresh = await request(adapter)
        assert (await adapter.session.set_checked(fresh, asyncio.Event())).reason == (
            "already_set"
        )
        assert native.writes == 1
        with pytest.raises(OSError, match=r"^unknown$") as error:
            await adapter.writer.write(selected.identity, desired=True)
        assert error.value.__cause__ is None
        assert error.value.__suppress_context__
        await adapter.close()

    asyncio.run(run())


def test_unexpected_verifier_error_preserves_unknown_effect() -> None:
    class BrokenVerifier(Native):
        def read_value(self) -> object:
            if self.writes:
                message = "SECRET"
                raise RuntimeError(message)
            return super().read_value()

    async def run() -> None:
        native = BrokenVerifier()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        result = await adapter.session.set_checked(
            await request(adapter), asyncio.Event()
        )
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert native.writes == 1
        assert "SECRET" not in str(result.to_dict())
        with pytest.raises(OSError, match=r"^unknown$") as error:
            await adapter.reader.read()
        assert error.value.__cause__ is None
        assert error.value.__suppress_context__
        await adapter.close()

    asyncio.run(run())


@pytest.mark.parametrize("after_write", [False, True])
def test_unexpected_permission_error_revokes_fail_closed(*, after_write: bool) -> None:
    class BrokenPermission(Native):
        def trusted(self) -> bool:
            if self.changed or self.writes:
                message = "SECRET"
                raise RuntimeError(message)
            return super().trusted()

    async def run() -> None:
        native = BrokenPermission()
        selected = SelectedCheckboxSelection(native, consent=True)
        adapter = SelectedCheckboxSession(selected)
        req = await request(adapter)
        native.changed = not after_write
        result = await adapter.session.set_checked(req, asyncio.Event())
        expected = ("mismatch", "unknown") if after_write else ("denied", "not_sent")
        assert (result.reason, result.effect) == expected
        assert native.writes == int(after_write)
        native.changed, native.writes = False, 0
        assert not selected.allowed()
        assert await adapter.session.observe() == {"reason": "denied"}
        await adapter.close()

    asyncio.run(run())


@pytest.mark.parametrize("operation", ["matches", "settable"])
def test_unexpected_writer_preflight_failure_is_unknown(operation: str) -> None:
    class PreflightNative(Native):
        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def fail_on_writer(self) -> None:
            self.calls += 1
            if self.calls == 3:  # noqa: PLR2004 -- initial, preflight read, writer.
                message = "SECRET"
                raise RuntimeError(message)

        def matches(self) -> bool:
            if operation == "matches":
                self.fail_on_writer()
            return super().matches()

        def settable(self) -> bool:
            if operation == "settable":
                self.fail_on_writer()
            return super().settable()

    async def run() -> None:
        native = PreflightNative()
        adapter = SelectedCheckboxSession(
            SelectedCheckboxSelection(native, consent=True)
        )
        req = await request(adapter)
        result = await adapter.session.set_checked(req, asyncio.Event())
        assert (result.reason, result.effect) == ("mismatch", "unknown")
        assert "SECRET" not in str(result.to_dict())
        assert native.writes == 0
        assert (
            await adapter.session.set_checked(req, asyncio.Event())
        ).reason == "stale"
        assert native.writes == 0
        # Independent observation clears pending; it does not retry the setter.
        fresh = await request(adapter)
        assert native.writes == 0
        result = await adapter.session.set_checked(fresh, asyncio.Event())
        assert (result.reason, result.effect) == ("confirmed", "applied")
        assert native.writes == 1
        await adapter.close()

    asyncio.run(run())
