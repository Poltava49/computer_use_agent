# Copyright 2026 Computer Use Agent contributors
"""Check that malformed operator input retains its closed invalid category."""

import json
import subprocess
import sys
from pathlib import Path


def test_invalid_operator_arguments_keep_category() -> None:
    script = (
        Path(__file__).resolve().parents[2] / "native/voice_trial/install_candidate.py"
    )
    result = subprocess.run(  # noqa: S603 - Invalid args cannot dispatch an action.
        [sys.executable, str(script), "--unknown", "PRIVATE_CANARY"],
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    assert result.returncode != 0
    assert result.stderr == ""
    assert "PRIVATE_CANARY" not in result.stdout
    response = json.loads(result.stdout)
    assert response["status"] == "rejected"
    assert response["phase"] == "validate"
    assert response["error"] == "invalid"
