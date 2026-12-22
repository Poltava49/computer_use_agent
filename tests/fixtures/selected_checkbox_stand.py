# Copyright 2026 Computer Use Agent contributors
"""Native-free selected-checkbox capability for real SDK subprocess tests."""

import asyncio
import sys
import time
from pathlib import Path

from computer_use_agent.selected_checkbox import (
    SelectedCheckboxSelection,
    SelectedCheckboxSession,
)

from computer_use_agent.execution import TargetChangedError
from computer_use_agent.mcp_stdio import serve

_MARKER = "SECRET-TITLE-PATH-NEIGHBOR"


class Native:
    def __init__(self, path: Path, mode: str) -> None:
        self.path, self.mode = path, mode
        self.checked = False
        self.writes = 0
        self.reads = 0

    def trusted(self) -> bool:
        return self.mode != "denied"

    def matches(self) -> bool:
        if self.mode == "changed" and self.reads:
            raise TargetChangedError(_MARKER)
        return True

    def read_value(self) -> object:
        self.reads += 1
        if self.mode == "unexpected":
            raise RuntimeError(_MARKER)
        if self.mode == "error":
            raise OSError(_MARKER)
        return self.checked

    def settable(self) -> bool:
        return True

    def set_value(self, *, desired: bool) -> None:
        self.writes += 1
        self.path.write_text(str(self.writes))
        if self.mode == "delayed":
            deadline = time.monotonic() + 10
            while not self.path.with_suffix(".release").exists():
                if time.monotonic() >= deadline:
                    raise OSError(_MARKER)
                time.sleep(0.01)
        self.checked = desired
        self.path.with_suffix(".done").touch()
        if self.mode == "effect_error":
            raise OSError(_MARKER)

    def close(self) -> None:
        self.path.with_suffix(".closed").touch()


async def main() -> None:
    native = Native(Path(sys.argv[1]), sys.argv[2])
    session = SelectedCheckboxSession(SelectedCheckboxSelection(native, consent=True))
    try:
        await serve(session.session)
    finally:
        await session.close()


if __name__ == "__main__":
    asyncio.run(main())
