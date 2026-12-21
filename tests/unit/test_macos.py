# Copyright 2026 Computer Use Agent contributors

import asyncio

import pytest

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


def test_owned_lifetime_and_revocation() -> None:
    child, native = Child(), Native()
    selected = Selection(child, native, consent=True)
    assert selected.allowed()
    child.exit_code = 0
    assert not selected.allowed()
    child.exit_code = None
    assert not selected.allowed()


@pytest.mark.parametrize("value", [None, 2, "true", 1.0])
def test_unsupported_value(value: object) -> None:
    async def run() -> None:
        native = Native()
        native.value = value
        adapter = MacSession(Selection(Child(), native, consent=True))
        assert await adapter.reader.read() is None

    asyncio.run(run())


def test_refusal_before_setter_and_unknown_after() -> None:
    async def run() -> None:
        native = Native()
        adapter = MacSession(Selection(Child(), native, consent=True))
        reading = await adapter.reader.read()
        assert reading is not None
        assert not await adapter.writer.write("foreign", desired=True)
        native.writable = False
        assert not await adapter.writer.write(reading.identity, desired=True)
        assert native.writes == 0
        native.writable = True
        native.error = True
        with pytest.raises(OSError, match="native_error"):
            await adapter.writer.write(reading.identity, desired=True)
        assert native.writes == 1

    asyncio.run(run())


def test_target_change_and_consent() -> None:
    async def run() -> None:
        native = Native()
        selection = Selection(Child(), native, consent=False)
        assert not selection.allowed()
        selection = Selection(Child(), native, consent=True)
        adapter = MacSession(selection)
        native.match = False
        assert await adapter.reader.read() is None
        assert not selection.allowed()
        native.match = True
        assert not selection.allowed()

    asyncio.run(run())


def test_readonly_preflight_and_permission_revocation() -> None:
    async def run() -> None:
        native = Native()
        selected = Selection(Child(), native, consent=True)
        adapter = MacSession(selected)
        native.writable = False
        assert await adapter.reader.read() is None
        native.trust = False
        assert not selected.allowed()
        native.trust = True
        assert not selected.allowed()

    asyncio.run(run())
