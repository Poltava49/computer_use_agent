# Copyright 2026 Computer Use Agent contributors
"""Private PTY adapter for fake-native CI and explicitly owned live fixtures."""

import asyncio
import os
import sys
from pathlib import Path

from computer_use_agent import checkbox_review_cli as cli
from computer_use_agent.execution import TargetChangedError


class Native:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.checked = False
        self.writes = 0

    def trusted(self) -> bool:
        return True

    def matches(self) -> bool:
        if self.path.with_suffix(".changed").exists():
            raise TargetChangedError("SECRET-PRIVATE-UI")
        return True

    def read_value(self) -> bool:
        return self.checked

    def settable(self) -> bool:
        return True

    def set_value(self, *, desired: bool) -> None:
        self.writes += 1
        self.checked = desired
        self.path.write_text(str(self.writes))

    def close(self) -> None:
        self.path.with_suffix(".closed").touch()


async def run() -> None:
    terminal_path, counter, mode, pid = sys.argv[1:]
    path = Path(counter)
    cli._terminal = lambda: cli.Terminal(  # noqa: SLF001 -- test-only transport seam.
        os.open(terminal_path, os.O_RDWR | os.O_NONBLOCK | os.O_NOCTTY)
    )
    if mode == "fake":
        cli._native = lambda *_args: Native(path)  # noqa: SLF001 -- CI never loads AX.
    elif mode != "real":
        raise ValueError
    original = cli.serve

    async def serve(session: cli.SelectedCheckboxSession) -> None:
        path.with_suffix(".served").touch()
        await original(session)  # type: ignore[arg-type] -- corrected when CLI API settles.

    cli.serve = serve  # type: ignore[assignment] -- fixture intercepts only serving marker.
    await cli.launch(int(pid), 0, (0, 0))


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except Exception:  # noqa: BLE001 -- no native diagnostics in fixture output.
        sys.stderr.write("review_stand_failed\n")
        sys.exit(1)
