# Copyright 2026 Computer Use Agent contributors

import json
import subprocess
import sys
from pathlib import Path


def test_installed_cfstring_codec(tmp_path: Path) -> None:
    stand = Path(__file__).parents[1] / "fixtures" / "cfstring_codec_stand.py"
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
        "status": "passed",
        "roundtrips": 3,
        "bound_refusals": 2,
        "safe_errors": 5,
        "creates": 5,
        "copies": 4,
        "releases": 9,
        "characters_calls": 2,
        "ownership_balanced": True,
    }
    assert result.stderr == ""
