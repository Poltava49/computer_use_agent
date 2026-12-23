# Copyright 2026 Computer Use Agent contributors

import json
import subprocess
import sys
from pathlib import Path


def test_installed_native_dispatch(tmp_path: Path) -> None:
    stand = Path(__file__).parents[1] / "fixtures" / "native_dispatch_stand.py"
    # The owned stand imports the installed package through isolated Python.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(stand)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert json.loads(result.stdout) == {
        "thread_reasons": ["launch_confirmed", "cancelled", "budget"],
        "helper_reasons": ["mismatch", "unsupported"],
        "attempts": 2,
        "independent_checks": 1,
    }
    assert result.stderr == ""
