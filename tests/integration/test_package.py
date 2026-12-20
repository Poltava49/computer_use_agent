# Copyright 2026 Computer Use Agent contributors

import subprocess
import sys
from pathlib import Path


def test_installed_contract(tmp_path: Path) -> None:
    script = """
from computer_use_agent import Status, is_success
print(is_success(Status.COMPLETED, verified=True))
print(is_success(Status.LIMIT_REACHED, verified=True))
"""
    # Fixed interpreter and literal script, no shell or external input.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        check=True,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.stdout.splitlines() == ["True", "False"]
