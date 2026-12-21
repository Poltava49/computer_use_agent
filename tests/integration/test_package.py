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


def test_contract_json_roundtrip(tmp_path: Path) -> None:
    script = """
import json
from computer_use_agent.contracts import SetCheckedRequest, ActionResult
data = dict(snapshot_id="bd3d8585-be45-4fdc-bcbe-62e887db2151",
            element_id="1fa4120e-191e-48f4-a7b6-cd5f30bad122", desired=True)
request = SetCheckedRequest.from_dict(json.loads(json.dumps(data)))
result = dict(status="completed", verified=True, effect="applied", reason="confirmed")
assert request.to_dict() == data
assert ActionResult.from_dict(json.loads(json.dumps(result))).to_dict() == result
"""
    # Fixed script and interpreter, no shell or untrusted arguments.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        check=True,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.stdout == ""
