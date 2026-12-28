# Copyright 2026 Computer Use Agent contributors
"""Verify the platform seen by the delayed picker SDK import."""

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import computer_use_agent.window_picker_cli as cli
from computer_use_agent.window_session import WindowSession


@contextmanager
def picker_platform() -> Iterator[None]:
    platform = sys.platform
    serve = cli.serve

    async def checked_serve(session: WindowSession) -> None:
        # Even on macOS, the CLI platform seam must not alias the process module.
        assert vars(cli)["sys"] is not sys
        assert sys.platform == platform
        await serve(session)

    with (
        patch.object(cli, "sys", SimpleNamespace(platform="darwin")),
        patch.object(cli, "serve", checked_serve),
    ):
        yield
