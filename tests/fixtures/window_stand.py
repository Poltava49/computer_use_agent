# Copyright 2026 Computer Use Agent contributors
"""Subprocess fixture; it never loads native frameworks."""

import asyncio
import sys
import time
from pathlib import Path

from computer_use_agent.window_contracts import NativeNode, NativeTree, WindowReadError
from computer_use_agent.window_mcp import serve
from computer_use_agent.window_session import WindowSession


class Reader:
    def __init__(self, mode: str, gate: Path) -> None:
        self.mode, self.gate = mode, gate

    def read(self) -> NativeTree:
        if self.mode == "unexpected":
            message = "SECRET window title/path"
            raise RuntimeError(message)
        if self.mode == "denied":
            reason = "denied"
            raise WindowReadError(reason)
        if self.mode == "delayed":
            self.gate.with_suffix(".ready").touch()
            deadline = time.monotonic() + 10
            while not self.gate.exists():
                if time.monotonic() >= deadline:
                    reason = "timeout"
                    raise WindowReadError(reason)
                time.sleep(0.01)
        return NativeTree(
            (
                NativeNode("window", None, 0, None),
                NativeNode("button", 0, 0, enabled=True),
            ),
            truncated=False,
        )

    def close(self) -> None:
        self.gate.with_suffix(".closed").touch()


async def main() -> None:
    session = WindowSession(Reader(sys.argv[1], Path(sys.argv[2])))
    try:
        await serve(session)
    finally:
        await session.close()


if __name__ == "__main__":
    asyncio.run(main())
