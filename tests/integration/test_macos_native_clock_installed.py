# Copyright 2026 Computer Use Agent contributors

import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("mode", ["import", "clock"])
def test_installed_clock_profile_and_lazy_import(tmp_path: Path, mode: str) -> None:
    stand = Path(__file__).parents[1] / "fixtures" / "macos_native_clock_stand.py"
    command = [sys.executable, "-I", str(stand)]
    if mode == "import":
        command.append(mode)
    result = subprocess.run(  # noqa: S603
        command,
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    expected = (
        {"lazy_import": True}
        if mode == "import"
        else {
            "synthetic_permit_boundary": True,
            "own_clock": sys.platform == "darwin"
            and sys.implementation.name == "cpython",
        }
    )
    assert json.loads(result.stdout) == expected
    assert result.stderr == ""
