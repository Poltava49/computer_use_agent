# Copyright 2026 Computer Use Agent contributors
"""Run the manual operator, actual CLI and controlling PTY against fake AX."""

import asyncio
import runpy
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("fail_first", [False, True])
def test_manual_native_operator_without_gui(
    tmp_path: Path, *, fail_first: bool
) -> None:
    helpers = runpy.run_path(
        str(Path(__file__).parents[1] / "manual/window_picker_smoke.py")
    )
    executable = tmp_path / "owned-app"
    executable.write_text(
        "#!" + sys.executable + "\n"
        "import json,sys,time\n"
        "from pathlib import Path\n"
        "Path(sys.argv[2]).write_text(json.dumps({'writes':0}))\n"
        "time.sleep(60)\n"
    )
    executable.chmod(0o700)
    run = helpers["run"]
    run.__globals__["_STAND"] = (
        Path(__file__).parents[1] / "fixtures/native_window_picker_fake.py"
    )
    progress: dict[str, object] = {"completed_cases": 0}
    calls: list[str] = []
    original_case = run.__globals__["case"]

    async def observed_case(root: Path, app: object, mode: str) -> None:
        calls.append(mode)
        await original_case(root, app, mode)
        if fail_first:
            message = "injected_case_failure"
            raise ValueError(message)

    run.__globals__["case"] = observed_case

    async def check() -> None:
        async with asyncio.timeout(30):
            await run(executable, progress)

    if fail_first:
        with pytest.raises(ValueError, match="injected_case_failure"):
            asyncio.run(check())
        assert calls == ["eof"]
        assert progress == {"completed_cases": 0, "stage": "eof"}
    else:
        asyncio.run(check())
        assert calls == ["eof", "term", "prompt"]
        assert progress == {"completed_cases": 3, "stage": "prompt"}
