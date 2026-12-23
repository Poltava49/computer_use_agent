# Copyright 2026 Computer Use Agent contributors

import json
import subprocess
import sys
from pathlib import Path


def test_installed_isolated_fake_probe(tmp_path: Path) -> None:
    stand = Path(__file__).parents[1] / "fixtures" / "owned_fixture_probe_stand.py"
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(stand)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        timeout=10,
    )
    assert json.loads(result.stdout) == {
        "strict_receipt": True,
        "fake_supervision": True,
        "installed_package": True,
    }
    assert result.stderr == b""
