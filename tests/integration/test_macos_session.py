# Copyright 2026 Computer Use Agent contributors

import asyncio
import threading
from contextlib import suppress

from computer_use_agent.contracts import SetCheckedRequest
from computer_use_agent.macos import MacSession, Selection


class Child:
    def __init__(self) -> None:
        self.exit_code: int | None = None

    def poll(self) -> int | None:
        return self.exit_code


class Native:
    def __init__(self) -> None:
        self.trust = True
        self.match = True
        self.value: object = False
        self.writable = True
        self.writes = 0
        self.error = False

    def trusted(self) -> bool:
        return self.trust

    def matches(self) -> bool:
        return self.match

    def read_value(self) -> object:
        return self.value

    def settable(self) -> bool:
        return self.writable

    def set_value(self, *, desired: bool) -> None:
        self.writes += 1
        if self.error:
            message = "native_error"
            raise OSError(message)
        self.value = desired


def test_owned_adapter_roundtrip() -> None:
    async def run() -> None:
        native = Native()
        selected = Selection(Child(), native, consent=True)
        adapter = MacSession(selected)
        core = adapter.session
        first = await core.observe()
        request = SetCheckedRequest.from_dict(
            {k: first[k] for k in ("snapshot_id", "element_id")} | {"desired": True}
        )
        assert (await core.set_checked(request, asyncio.Event())).reason == "confirmed"
        fresh = await core.observe()
        request = SetCheckedRequest.from_dict(
            {k: fresh[k] for k in ("snapshot_id", "element_id")} | {"desired": True}
        )
        assert (
            await core.set_checked(request, asyncio.Event())
        ).reason == "already_set"
        assert native.writes == 1

    asyncio.run(run())


def test_direct_cancellation_retains_native_worker() -> None:
    entered, release = threading.Event(), threading.Event()

    class Delayed(Native):
        def set_value(self, *, desired: bool) -> None:
            entered.set()
            assert release.wait(3)
            super().set_value(desired=desired)

    async def run() -> None:
        native = Delayed()
        adapter = MacSession(Selection(Child(), native, consent=True))
        reading = await adapter.reader.read()
        assert reading is not None
        task = asyncio.create_task(adapter.writer.write(reading.identity, desired=True))
        assert await asyncio.to_thread(entered.wait, 3)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done()
        release.set()
        with suppress(asyncio.CancelledError):
            await task
        assert task.cancelled()
        assert native.writes == 1
        assert (await adapter.reader.read()) == reading.__class__(
            identity=reading.identity, checked=True
        )

    asyncio.run(run())


def test_cancelled_native_failure_preserves_cancellation() -> None:
    entered, release = threading.Event(), threading.Event()

    class Broken(Native):
        def set_value(self, *, desired: bool) -> None:
            entered.set()
            assert release.wait(3)
            message = "private native error"
            raise OSError(message)

    async def run() -> None:
        adapter = MacSession(Selection(Child(), Broken(), consent=True))
        reading = await adapter.reader.read()
        assert reading is not None
        task = asyncio.create_task(adapter.writer.write(reading.identity, desired=True))
        assert await asyncio.to_thread(entered.wait, 3)
        task.cancel()
        await asyncio.sleep(0)
        release.set()
        with suppress(asyncio.CancelledError):
            await task
        assert task.cancelled()

    asyncio.run(run())


def test_cancelled_read_returns_before_native_completion() -> None:
    entered, release = threading.Event(), threading.Event()

    class Slow(Native):
        def read_value(self) -> object:
            entered.set()
            assert release.wait(3)
            return False

    async def run() -> None:
        adapter = MacSession(Selection(Child(), Slow(), consent=True))
        task = asyncio.create_task(adapter.reader.read())
        assert await asyncio.to_thread(entered.wait, 3)
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        assert task.cancelled()
        release.set()

    asyncio.run(run())
