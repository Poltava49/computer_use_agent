# Copyright 2026 Computer Use Agent contributors
"""Observe the offline active gate independently of runner teardown."""

from __future__ import annotations

import asyncio
import json
import os
import stat
from contextlib import contextmanager
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

_LIMIT = 4096


def marker(path: Path) -> str:
    try:
        regular = stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return "absent"
    except OSError:
        return "unknown"
    return "present" if regular else "unknown"


def reject_constant(value: str) -> None:
    raise ValueError


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def cleanup(root: Path) -> str:
    path = root / "state.json"
    if marker(path) != "present":
        return "unknown"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return "unknown"
            raw = os.read(fd, _LIMIT + 1)
        finally:
            os.close(fd)
        if len(raw) > _LIMIT:
            return "unknown"
        data = json.loads(
            raw.decode(),
            parse_constant=reject_constant,
            object_pairs_hook=unique_object,
        )
    except (OSError, ValueError, RecursionError):
        return "unknown"
    if isinstance(data, dict) and data.get("cleanup") in ("complete", "failed"):
        return str(data["cleanup"])
    return "unknown"


class Snapshot(NamedTuple):
    primary: str
    task_done: bool
    execution: str
    mcp: str
    active: str


async def drain(task: asyncio.Task[str]) -> asyncio.CancelledError | None:
    cancellation = None
    if not task.done():
        task.cancel()
    # Defer cancellation only until the runner has settled and evidence is saved.
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError as exc:
            cancellation = exc
    return cancellation


class Probe:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.snapshot: Snapshot | None = None
        self.note = ""

    @contextmanager
    def annotate(self) -> Iterator[None]:
        try:
            yield
        except (Exception, asyncio.CancelledError) as exc:
            if self.note:
                exc.add_note(self.note)
            raise

    async def observe(self, task: asyncio.Task[str], deadline: asyncio.Timeout) -> None:
        primary = "error"
        try:
            while (signal := marker(self.root / "fake.active")) != "present":
                if signal == "unknown":
                    raise OSError
                if task.done():
                    primary = "early_done"
                    raise AssertionError
                await asyncio.sleep(0.01)
            primary = "ready"
        except asyncio.CancelledError:
            primary = "deadline" if deadline.expired() else "cancelled"
            raise
        finally:
            self.snapshot = Snapshot(
                primary,
                task.done(),
                marker(self.root / "fake-executions"),
                marker(self.root / "mcp.pid"),
                marker(self.root / "fake.active"),
            )

    async def cancel(self, task: asyncio.Task[str], deadline: asyncio.Timeout) -> str:
        try:
            await self.observe(task, deadline)
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.wait({task})
        finally:
            cancellation = await drain(task)
            if task.cancelled():
                unwind = "cancelled"
            else:
                unwind = "error" if task.exception() is not None else "returned"
            assert self.snapshot is not None
            self.note = json.dumps(
                {
                    **self.snapshot._asdict(),
                    "unwind": unwind,
                    "cleanup": cleanup(self.root),
                }
            )
            if cancellation is not None:
                raise cancellation
        return task.result()
