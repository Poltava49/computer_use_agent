# Copyright 2026 Computer Use Agent contributors

import json
import subprocess
import sys
from pathlib import Path


def test_installed_text_execution(tmp_path: Path) -> None:
    stand = Path(__file__).parents[1] / "fixtures" / "text_execution_stand.py"
    # Fixed interpreter and owned fake stand; isolated installed-package import.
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
            "confirmed",
            "already_set",
            "content_changed",
            "cancelled",
            "mismatch",
        ],
        "writes": 3,
        "verifications": 5,
        "neighbor_unchanged": True,
    }
    assert result.stderr == ""
