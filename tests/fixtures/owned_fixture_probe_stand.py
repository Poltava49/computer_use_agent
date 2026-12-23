# Copyright 2026 Computer Use Agent contributors

"""Exercise the development harness in an isolated installed interpreter."""

import json
import runpy
import sys
from pathlib import Path

from computer_use_agent.contracts import ActionResult  # installed-package boundary

MODULE = runpy.run_path(
    str(Path(__file__).parents[1] / "manual" / "owned_fixture_probe.py")
)
Observation = MODULE["Observation"]
VALUE = {
    "schema_version": 1,
    "stage": "runtime_observations",
    "status": "passed",
    "reason": "none",
    "self_case_passed": True,
    "other_build_case_passed": True,
    "same_build_case_passed": True,
    "children_spawned": 2,
    "children_reaped": 2,
    "active_children": 0,
    "intentional_execs": 2,
    "all_owned_rights_closed": True,
    "cleanup_unknown": False,
    "native_bridge_proof": False,
}


class Stand:
    def __init__(self) -> None:
        self.step = 0
        self.log: list[object] = []

    def admit(self) -> bool:
        return True

    def reserve(self) -> "Stand":
        return self

    def now(self) -> float:
        return 0.0

    def grace(self, seconds: float) -> None:
        self.log.append(seconds)

    def start(self) -> None:
        self.log.append("start")

    def observe(self, remaining: float) -> object:
        self.step += 1
        if self.step == 1:
            return Observation(
                stdout_eof=True,
                stderr_eof=True,
                stdout=(json.dumps(VALUE) + "\n").encode(),
            )
        return Observation(exited=True)

    def term_group(self) -> None:
        self.log.append("term")

    def kill_group(self) -> None:
        self.log.append("kill")

    def wait(self) -> int:
        self.log.append("wait")
        return 0

    def close(self) -> None:
        self.log.append("close")


stand = Stand()
result = MODULE["supervise"](stand)
assert result.to_dict()["native_receipt"] == VALUE
assert stand.log == ["start", "wait", "close"]
assert (
    ActionResult.from_dict(
        {
            "status": "completed",
            "verified": True,
            "effect": "applied",
            "reason": "confirmed",
        }
    ).verified
    is True
)
sys.stdout.write(
    json.dumps(
        {"strict_receipt": True, "fake_supervision": True, "installed_package": True}
    )
    + "\n"
)
