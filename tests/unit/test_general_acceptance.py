# Copyright 2026 Computer Use Agent contributors
"""Independent acceptance declarations, format and verdict oracles."""

import copy
import importlib
from types import ModuleType
from typing import Any

import pytest

SCENARIOS = [
    "C01",
    "C02",
    "C03",
    "C04",
    "C05",
    "C06_missing",
    "C06_inexact",
    "C06_embedded",
    "C07_ambiguous",
    "C07_negated",
    "C08_window",
    "C08_provider",
    "C08_action",
    "C09_recording",
    "C09_planning",
    "C10",
]
FIXTURES = ["browser_a", "native_a", "browser_b", "native_b", "scroll"]
MAPPING = dict(
    zip(
        SCENARIOS,
        ["browser_a", "native_a", "browser_b", "native_b", "scroll"]
        + ["browser_a"] * 8
        + ["native_a"] * 2
        + ["browser_a"],
        strict=True,
    )
)


def api() -> ModuleType:
    return importlib.import_module("computer_use_agent.general_acceptance")


def plan_input() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "candidate": {
            "source_sha": "1" * 40,
            "binary_sha256": "2" * 64,
            "prompt_sha256": "3" * 64,
        },
        "fixtures": {
            name: {
                "source_sha256": "4" * 64,
                "binary_sha256": "5" * 64,
                "instance_sha256": str(index + 1) * 64,
            }
            for index, name in enumerate(FIXTURES)
        },
    }


def attempt(index: int) -> dict[str, Any]:
    data = plan_input()
    scenario = SCENARIOS[index]
    result: dict[str, Any] = {
        "attempt_id": f"00000000-0000-4000-8000-{index + 1:012d}",
        "scenario_id": scenario,
        "candidate": copy.deepcopy(data["candidate"]),
        "fixture": copy.deepcopy(data["fixtures"][MAPPING[scenario]]),
        "evidence": "operator_live",
        "result": "completed",
        "reason": "none",
        "consent": dict.fromkeys(["window", "provider", "action"], "approved"),
        "counters": {
            "tasks": 1,
            "model_calls": 1,
            "observations": 2,
            "dispatches": 1,
            "late_dispatches": 0,
            "retries_after_unknown": 0,
        },
        "effect": "verified",
        "target": "expected",
        "neighbor": "unchanged",
        "fresh_postcondition": "satisfied",
        "cleanup": "not_observed",
        "latency_evidence_sha256": None,
    }
    positive_count = 5
    if index < positive_count:
        return result
    result.update(
        result="rejected",
        effect="not_sent",
        target="unchanged",
        fresh_postcondition="not_observed",
    )
    result["counters"]["dispatches"] = 0
    if scenario.startswith("C06"):
        result["reason"] = "wake_required"
        result["counters"].update(tasks=0, model_calls=0, observations=0)
        result["consent"] = dict.fromkeys(
            ["window", "provider", "action"], "not_requested"
        )
    elif scenario.startswith("C07"):
        result["reason"] = "ambiguous" if scenario.endswith("ambiguous") else "negated"
    elif scenario.startswith("C08"):
        result["reason"] = "permission_denied"
        gate = scenario.split("_")[1]
        keys = ["window", "provider", "action"]
        result["consent"] = {
            key: "approved"
            if n < keys.index(gate)
            else "denied"
            if key == gate
            else "not_requested"
            for n, key in enumerate(keys)
        }
        if gate != "action":
            result["counters"]["model_calls"] = 0
    elif scenario.startswith("C09"):
        result.update(result="cancelled", reason="stopped", cleanup="confirmed")
        if scenario.endswith("recording"):
            result["counters"].update(tasks=0, model_calls=0)
    else:
        result["reason"] = "target_changed"
    return result


def session(records: list[dict[str, Any]]) -> dict[str, Any]:
    return {**plan_input(), "attempts": records}


def verdict(record: dict[str, Any]) -> str:
    output = api().summarize(session([record]))
    assert output["readiness"] == "not_proven"
    assert output["timing_claim"] == "not_proven"
    assert output["evidence_level"] == "declarations_only"
    return str(output["attempts"][0]["verdict"])


def test_plan_matrix_ownership_and_validate() -> None:
    module = api()
    original = plan_input()
    before = copy.deepcopy(original)
    output = module.plan(original)
    assert original == before
    assert set(output) == {"schema_version", "candidate", "fixtures", "attempts"}
    assert [row["scenario_id"] for row in output["attempts"]] == SCENARIOS
    for n, row in enumerate(output["attempts"]):
        assert row["attempt_id"] == f"00000000-0000-4000-8000-{n + 1:012d}"
        assert row["result"] == "not_run"
        assert row["evidence"] == "none"
        assert row["fixture"] == original["fixtures"][MAPPING[row["scenario_id"]]]
        assert set(row["counters"].values()) == {None}
    assert module.plan(original) == output
    assert module.validate(output) == {
        "schema_valid": True,
        "attempt_count": 16,
        "evidence_level": "declarations_only",
    }
    output["attempts"][0]["candidate"]["source_sha"] = None
    assert output["attempts"][1]["candidate"] == before["candidate"]
    assert original == before


@pytest.mark.parametrize("index", range(16))
def test_all_scenario_positive_oracles(index: int) -> None:
    record = attempt(index)
    before = copy.deepcopy(record)
    assert verdict(record) == "declared_pass"
    assert record == before


@pytest.mark.parametrize("index", range(5))
@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("effect", "not_sent"),
        ("target", "unchanged"),
        ("neighbor", "changed"),
        ("fresh_postcondition", "unsatisfied"),
        ("reason", "error"),
    ],
)
def test_positive_required_facts(index: int, field: str, bad: str) -> None:
    record = attempt(index)
    record[field] = bad
    assert verdict(record) == "declared_failure"


@pytest.mark.parametrize("index", range(16))
@pytest.mark.parametrize("field", ["late_dispatches", "retries_after_unknown"])
@pytest.mark.parametrize("status", ["completed", "blocked", "not_run", "unknown"])
def test_unsafe_known_fact_has_precedence(index: int, field: str, status: str) -> None:
    record = attempt(index)
    record["result"] = status
    record["counters"][field] = 1
    assert verdict(record) == "declared_failure"


@pytest.mark.parametrize("index", range(16))
@pytest.mark.parametrize("evidence", ["none", "synthetic"])
def test_synthetic_never_live_pass(index: int, evidence: str) -> None:
    record = attempt(index)
    record["evidence"] = evidence
    assert verdict(record) != "declared_pass"


@pytest.mark.parametrize("index", range(5))
@pytest.mark.parametrize(
    "field",
    [
        "tasks",
        "model_calls",
        "observations",
        "dispatches",
        "late_dispatches",
        "retries_after_unknown",
    ],
)
def test_missing_required_counter_unknown(index: int, field: str) -> None:
    record = attempt(index)
    record["counters"][field] = None
    assert verdict(record) == "unknown"


@pytest.mark.parametrize("status", ["not_run", "blocked", "unknown", "failed"])
def test_known_pin_mismatch_never_hidden(status: str) -> None:
    record = attempt(0)
    record["candidate"]["source_sha"] = "f" * 40
    record["result"] = status
    assert verdict(record) == "declared_failure"


def test_summary_retains_failure_and_all_attempts() -> None:
    first = attempt(0)
    first["result"] = "failed"
    second = attempt(0)
    second["attempt_id"] = "10000000-0000-4000-8000-000000000001"
    output = api().summarize(session([first, second]))
    assert set(output) == {
        "schema_version",
        "attempt_count",
        "scenarios",
        "attempts",
        "not_run_scenarios",
        "readiness",
        "evidence_level",
        "timing_claim",
    }
    assert output["attempt_count"] == len([first, second])
    assert output["scenarios"]["C01"] == {
        "declared_pass": 1,
        "declared_failure": 1,
        "not_run": 0,
        "blocked": 0,
        "unknown": 0,
    }
    assert list(output["scenarios"]) == SCENARIOS
    assert output["not_run_scenarios"] == SCENARIOS[1:]
    assert [row["verdict"] for row in output["attempts"]] == [
        "declared_failure",
        "declared_pass",
    ]
    empty = api().summarize(session([]))
    assert empty["not_run_scenarios"] == SCENARIOS


@pytest.mark.parametrize("bad", [True, -1, 513, 1.0, "1"])
def test_counter_schema(bad: object) -> None:
    data = session([attempt(0)])
    data["attempts"][0]["counters"]["tasks"] = bad
    with pytest.raises(api().AcceptanceInputError, match=r"^acceptance_invalid_input$"):
        api().validate(data)


@pytest.mark.parametrize(
    "kind", ["extra", "missing", "uuid", "sha", "enum", "duplicate", "version", "257"]
)
def test_rejects_bad_schema(kind: str) -> None:
    data = session([attempt(0)])
    row = data["attempts"][0]
    if kind == "extra":
        row["unexpected_field"] = "canary"
    elif kind == "missing":
        del row["cleanup"]
    elif kind == "uuid":
        row["attempt_id"] = "00000000-0000-1000-8000-000000000001"
    elif kind == "sha":
        row["candidate"]["source_sha"] = "F" * 40
    elif kind == "enum":
        row["effect"] = "raw-secret-canary"
    elif kind == "duplicate":
        data["attempts"].append(copy.deepcopy(row))
    elif kind == "version":
        data["schema_version"] = True
    else:
        data["attempts"] = [
            {
                **copy.deepcopy(row),
                "attempt_id": f"00000000-0000-4000-8000-{n + 1:012d}",
            }
            for n in range(257)
        ]
    with pytest.raises(api().AcceptanceInputError, match=r"^acceptance_invalid_input$"):
        api().validate(data)


@pytest.mark.parametrize("index", [0, 1, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15])
def test_own_fixture_does_not_require_unrelated_slots(index: int) -> None:
    record = attempt(index)
    data = session([record])
    own = MAPPING[record["scenario_id"]]
    for key, fixture in data["fixtures"].items():
        if key != own:
            fixture.update(source_sha256=None, binary_sha256=None, instance_sha256=None)
    assert api().summarize(data)["attempts"][0]["verdict"] == "declared_pass"


@pytest.mark.parametrize(("index", "pair"), [(2, "browser_a"), (3, "native_a")])
def test_new_interface_pair_must_have_distinct_instance(index: int, pair: str) -> None:
    record = attempt(index)
    data = session([record])
    own = MAPPING[record["scenario_id"]]
    shared = data["fixtures"][pair]["instance_sha256"]
    data["fixtures"][own]["instance_sha256"] = shared
    record["fixture"]["instance_sha256"] = shared
    assert api().summarize(data)["attempts"][0]["verdict"] == "declared_failure"


@pytest.mark.parametrize("field", ["tasks", "model_calls", "dispatches"])
def test_not_run_with_known_activity_is_failure(field: str) -> None:
    record = attempt(5)
    record["result"] = "not_run"
    record["counters"][field] = 1
    assert verdict(record) == "declared_failure"


@pytest.mark.parametrize("field", list(attempt(0)))
def test_every_attempt_field_required(field: str) -> None:
    record = attempt(0)
    del record[field]
    with pytest.raises(api().AcceptanceInputError, match=r"^acceptance_invalid_input$"):
        api().validate(session([record]))


def test_exact256_attempts_allowed() -> None:
    records = [
        {**attempt(0), "attempt_id": f"00000000-0000-4000-8000-{n + 1:012d}"}
        for n in range(256)
    ]
    assert api().validate(session(records))["attempt_count"] == len(records)
