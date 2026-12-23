# Copyright 2026 Computer Use Agent contributors

import json
import subprocess
import sys
from pathlib import Path


def test_installed_application_launch(tmp_path: Path) -> None:
    stand = Path(__file__).parents[1] / "fixtures" / "application_launch_stand.py"
    # Fixed interpreter and owned fake stand use isolated installed-package imports.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(stand)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert json.loads(result.stdout) == {
        "reasons": [
            "launch_confirmed",
            "already_running",
            "mismatch",
            "cancelled",
            "mismatch",
        ],
        "attempts": 4,
    }
    assert result.stderr == ""
