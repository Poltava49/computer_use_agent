# Copyright 2026 Computer Use Agent contributors

import asyncio
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Literal

import anyio
import pytest
from anyio.streams.memory import MemoryObjectReceiveStream, MemoryObjectSendStream
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.shared.message import SessionMessage

_SERVER = """
import json, sys
request = json.loads(sys.stdin.readline())
assert request["method"] == "initialize"
result = {"protocolVersion": request["params"]["protocolVersion"],
          "capabilities": {}, "serverInfo": {"name": "stand", "version": "1"}}
print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
sys.stdin.read()
"""


@dataclass(frozen=True)
class Primary:
    phase: Literal["initialize"]
    held: bool
    cancelled: bool
    expired: bool


@dataclass
class Gate:
    held: asyncio.Event = field(default_factory=asyncio.Event)
    release: asyncio.Event = field(default_factory=asyncio.Event)
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    broken: bool = False


@asynccontextmanager
async def hold_response(
    reader: MemoryObjectReceiveStream[SessionMessage | Exception],
    gate: Gate,
) -> AsyncIterator[None]:
    original = MemoryObjectSendStream.send

    async def send(sender: MemoryObjectSendStream[object], item: object) -> None:
        # Only the paired endpoints share this state. Statistics cannot identify them.
        if (
            sender._state is not reader._state  # noqa: SLF001
            or not isinstance(item, SessionMessage)
            or not isinstance(item.message.root, types.JSONRPCResponse)
        ):
            await original(sender, item)
            return
        gate.held.set()
        await gate.release.wait()
        try:
            await original(sender, item)
        except anyio.BrokenResourceError:
            gate.broken = True
            raise
        finally:
            gate.finished.set()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(MemoryObjectSendStream, "send", send)
        try:
            yield
        finally:
            gate.release.set()


def single_broken(error: BaseException) -> bool:
    while isinstance(error, BaseExceptionGroup):
        if len(error.exceptions) != 1:
            return False
        error = error.exceptions[0]
    return isinstance(error, anyio.BrokenResourceError)


async def run_scenario(gate: Gate) -> None:
    server = StdioServerParameters(command=sys.executable, args=["-I", "-c", _SERVER])
    owner = asyncio.current_task()
    assert owner is not None
    initial_cancellations = owner.cancelling()
    closed = False
    outcome: Literal["clean", "broken_resource", "unexpected"] = "clean"
    async with asyncio.timeout(15) as deadline:
        try:
            async with (
                stdio_client(server) as (reader, writer),
                hold_response(reader, gate),
            ):
                async with ClientSession(reader, writer) as session:
                    async with asyncio.TaskGroup() as tasks:
                        pending = tasks.create_task(session.initialize())
                        await gate.held.wait()
                        assert pending.cancel()
                    primary = Primary(
                        "initialize",
                        gate.held.is_set(),
                        pending.cancelled(),
                        deadline.expired(),
                    )
                closed = reader.statistics().open_receive_streams == 0
                assert closed
                gate.release.set()
                await gate.finished.wait()
        except (anyio.BrokenResourceError, BaseExceptionGroup) as error:
            if not gate.broken or not single_broken(error):
                outcome = "unexpected"
                raise
            # AnyIO can surface only the transport failure while unwinding.
            # Its own cancellation has been balanced on task group exit.
            if owner.cancelling() > initial_cancellations or deadline.expired():
                raise asyncio.CancelledError from error
            if not closed:
                raise
            outcome = "broken_resource"
    assert primary == Primary("initialize", held=True, cancelled=True, expired=False)
    assert closed
    assert gate.finished.is_set()
    assert gate.broken
    assert outcome == "broken_resource"


def test_cancel_before_initialize_response() -> None:
    asyncio.run(run_scenario(Gate()))


def test_external_cancel_during_transport_failure() -> None:
    class CancelOwner(asyncio.Event):
        def __init__(self, owner: asyncio.Task[None]) -> None:
            super().__init__()
            self.owner = owner

        def set(self) -> None:
            self.owner.cancel()
            super().set()

    async def run() -> None:
        owner = asyncio.current_task()
        assert owner is not None
        gate = Gate(finished=CancelOwner(owner))
        try:
            await run_scenario(gate)
        finally:
            assert gate.finished.is_set()
            assert gate.broken

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())


def test_transport_error_boundary() -> None:
    broken = anyio.BrokenResourceError()
    assert single_broken(broken)
    assert single_broken(ExceptionGroup("outer", [ExceptionGroup("inner", [broken])]))
    assert not single_broken(ExceptionGroup("two", [broken, broken]))
    assert not single_broken(ExceptionGroup("mixed", [broken, ValueError()]))
    assert not single_broken(asyncio.CancelledError())


@pytest.mark.parametrize("expire", [True, False])
def test_interrupted_gate(*, expire: bool) -> None:
    async def run() -> None:
        original = MemoryObjectSendStream.send
        gate = Gate()
        sender, reader = anyio.create_memory_object_stream[SessionMessage | Exception](
            0
        )
        response = SessionMessage(
            types.JSONRPCMessage(types.JSONRPCResponse(jsonrpc="2.0", id=0, result={}))
        )

        async def hold() -> None:
            async with asyncio.timeout(None) as deadline:
                async with hold_response(reader, gate):
                    if expire:
                        deadline.reschedule(asyncio.get_running_loop().time())
                    await sender.send(response)

        async with sender, reader:
            task = asyncio.create_task(hold())
            try:
                async with asyncio.timeout(15):
                    await gate.held.wait()
            finally:
                if not gate.held.is_set():
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            if not expire:
                task.cancel()
            with pytest.raises(TimeoutError if expire else asyncio.CancelledError):
                await task
        assert gate.release.is_set()
        assert MemoryObjectSendStream.send is original

    asyncio.run(run())


def test_external_cancel_when_response_held() -> None:
    async def run() -> None:
        owner = asyncio.current_task()
        assert owner is not None

        class CancelOnHeld(asyncio.Event):
            def set(self) -> None:
                super().set()
                assert owner is not None
                owner.cancel()

        gate = Gate(held=CancelOnHeld())
        try:
            await run_scenario(gate)
        finally:
            assert gate.held.is_set()
            assert gate.release.is_set()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
