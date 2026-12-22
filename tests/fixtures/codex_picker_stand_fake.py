# Copyright 2026 Computer Use Agent contributors
"""Publish independently inspected FFI state after the real picker exits."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import picker_stand
from catalog_ffi import FakeAPI

from computer_use_agent.checkbox_review_cli import Terminal as BaseTerminal

_instances: list[FakeAPI] = []


class Recorder(FakeAPI):
    def __init__(self) -> None:
        super().__init__()
        _instances.append(self)


async def run() -> None:
    marker = Path(sys.argv[2])
    (marker.parent / "mcp.pid").write_text(str(os.getpid()))

    class Terminal(BaseTerminal):
        def _prompt(self, data: bytes, deadline: float) -> None:
            assert not marker.with_suffix(".served").exists()
            phase = "pick" if b"Reply PICK N" in data else "confirm"
            with (marker.parent / "phases").open("a") as stream:
                stream.write(phase + "\n")
            super()._prompt(data, deadline)

    try:
        with (
            patch.object(picker_stand, "FakeAPI", Recorder),
            patch.object(picker_stand, "Terminal", Terminal),
        ):
            await picker_stand.run()
    finally:
        if _instances:
            api = _instances[0]
            assert all(value == 0 for value in api.refs.values())
            (marker.parent / "fixture.json").write_text(
                json.dumps(
                    {
                        "selected_checked": api.checked,
                        "sibling_checked": api.sibling_checked,
                        "selected_writes": api.selected_writes,
                        "sibling_writes": api.sibling_writes,
                        "forbidden_actions": sum(
                            name == "AXUIElementPerformAction" for name, _ in api.calls
                        ),
                    }
                )
            )


if __name__ == "__main__":
    asyncio.run(run())
