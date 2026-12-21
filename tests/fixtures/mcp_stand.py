# Copyright 2026 Computer Use Agent contributors

"""Subprocess-only fixture. File side channel never belongs to production MCP."""

import asyncio
import sys
import time
from pathlib import Path

from computer_use_agent.execution import Reading, Session
from computer_use_agent.mcp_stdio import serve

_MARKER = "SECRET-TITLE-PATH-NEIGHBOR"


def wait_release(path: Path) -> None:
    deadline = time.monotonic() + 3
    while not path.exists() and time.monotonic() < deadline:
        time.sleep(0.01)


class Stand:
    def __init__(self, path: Path, mode: str) -> None:
        self.path = path
        self.mode = mode
        self.checked = False
        self.writes = 0

    def allowed(self) -> bool:
        return self.mode != "denied"

    async def read(self) -> Reading:
        if self.mode == "error":
            raise OSError(_MARKER)
        if self.mode == "unexpected":
            raise RuntimeError(_MARKER)
        return Reading(_MARKER, self.checked)

    async def write(self, identity: str, *, desired: bool) -> bool:
        self.writes += 1
        self.path.write_text(str(self.writes))
        if self.mode == "delayed":
            await asyncio.to_thread(wait_release, self.path.with_suffix(".release"))
        self.checked = desired
        self.path.with_suffix(".done").touch()
        return True


async def main() -> None:
    stand = Stand(Path(sys.argv[1]), sys.argv[2])
    await serve(Session(stand, stand, stand, stand, time.monotonic))


if __name__ == "__main__":
    asyncio.run(main())
