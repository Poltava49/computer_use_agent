# Copyright 2026 Computer Use Agent contributors

import subprocess
import sys
from pathlib import Path


def test_installed_text_contract_roundtrip(tmp_path: Path) -> None:
    script = """
import json
from computer_use_agent import Status
from computer_use_agent.text_contracts import (
    TextProposal, TextApplyRequest, PreparedTextPlan, TextActionResult,
)
identifier = "bd3d8585-be45-4fdc-bcbe-62e887db2151"
proposal = dict(snapshot_id=identifier, element_id=identifier,
                desired_text=" \\r\\n\\x00e\\u0301🦊 ")
receipt = dict(plan_id=identifier, ttl_ms=10000)
request = dict(plan_id=identifier)
conflict = dict(status="failed", verified=False, effect="not_sent",
                reason="content_changed")
for contract, data in ((TextProposal, proposal), (PreparedTextPlan, receipt),
                       (TextApplyRequest, request), (TextActionResult, conflict)):
    wire = json.loads(json.dumps(data))
    assert contract.from_dict(wire).to_dict() == data
assert TextActionResult.from_dict(conflict).status is Status.FAILED
assert set(PreparedTextPlan.from_dict(receipt).to_dict()) == {"plan_id", "ttl_ms"}
try:
    TextProposal.from_dict(proposal | {"desired_text": "\\ud800"})
except ValueError as error:
    assert str(error) == "Invalid text contract"
else:
    raise AssertionError("surrogate accepted")
print("text-contracts-roundtrip-ok")
"""
    # Fixed interpreter and script; isolated installed import, no shell or GUI.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        check=True,
        text=True,
        capture_output=True,
        timeout=10,
    )
    assert result.stdout == "text-contracts-roundtrip-ok\n"
    assert result.stderr == ""
