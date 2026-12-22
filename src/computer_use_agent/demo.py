# Copyright 2026 Computer Use Agent contributors

"""Explicit in-memory demo, with no operating system automation."""

import argparse
import asyncio
import time

from computer_use_agent.execution import Reading, Session
from computer_use_agent.lifecycle import ShutdownError, supervise
from computer_use_agent.mcp_stdio import serve


class DemoCheckbox:
    """In-memory checkbox for an explicitly selected demonstration."""

    def __init__(self) -> None:
        """Start the demonstration unchecked."""
        self.checked = False

    def allowed(self) -> bool:
        """Authorize only this in-memory demonstration object."""
        return True

    async def read(self) -> Reading:
        """Read the demonstration checkbox."""
        return Reading("demo-checkbox", self.checked)

    async def write(self, identity: str, *, desired: bool) -> bool:
        """Write only the known demonstration checkbox."""
        if identity != "demo-checkbox":
            return False
        self.checked = desired
        return True


def main() -> None:
    """Require explicit demo mode before starting the MCP stdio server."""
    parser = argparse.ArgumentParser(description="MCP in-memory checkbox demonstration")
    parser.add_argument("--demo", action="store_true", required=True)
    parser.parse_args()
    demo = DemoCheckbox()
    session = Session(demo, demo, demo, demo, time.monotonic)
    try:
        asyncio.run(supervise(serve(session)))
    except ShutdownError:
        parser.exit(143, "demo_cancelled\n")
    except Exception:  # noqa: BLE001 -- never expose private transport diagnostics.
        parser.exit(1, "demo_unavailable\n")


if __name__ == "__main__":
    main()
