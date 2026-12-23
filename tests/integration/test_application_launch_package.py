# Copyright 2026 Computer Use Agent contributors

import subprocess
import sys
from pathlib import Path


def test_installed_application_launch_contracts(tmp_path: Path) -> None:
    script = """
import json
from computer_use_agent.application_launch_contracts import (
    LaunchOffer, LaunchRequest, LaunchResult,
)
identifier = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
for contract, data in (
    (LaunchRequest, dict(launch_id=identifier)),
    (LaunchOffer, dict(launch_id=identifier, ttl_ms=10000)),
    (LaunchResult, dict(status="completed", verified=True,
                        effect="applied", reason="launch_confirmed")),
    (LaunchResult, dict(status="cancelled", verified=False,
                        effect="unknown", reason="cancelled")),
):
    encoded = json.dumps(data)
    instance = contract.from_dict(json.loads(encoded))
    assert json.loads(json.dumps(instance.to_dict())) == data
    poisoned = dict(data, path="private-marker")
    try:
        contract.from_dict(poisoned)
    except ValueError as error:
        assert str(error) == "Invalid contract"
        assert "private-marker" not in str(error)
    else:
        raise AssertionError("extra field accepted")
try:
    LaunchOffer.from_dict(dict(launch_id=identifier, ttl_ms=True))
except ValueError:
    pass
else:
    raise AssertionError("boolean TTL accepted")
print("launch-contracts-ok")
"""
    # Fixed interpreter and script; isolated import exercises the installed package.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        check=True,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.stdout == "launch-contracts-ok\n"
    assert result.stderr == ""
