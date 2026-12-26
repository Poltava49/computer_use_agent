# Copyright 2026 Computer Use Agent contributors

"""Evaluate cumulative role checks without accepting or merging work."""

import hashlib
import json

from pydantic import ValidationError

from agents.contracts import State


def _require(reason: str, *, condition: bool) -> None:
    if not condition:
        raise ValueError(reason)


def _needed[T](field: T | None, name: str) -> T:
    if field is None:
        message = f"Missing {name}"
        raise ValueError(message)
    return field


def technical_writer(data: object) -> State:
    """Check all supplied records, allowing omission but never explicit null."""
    try:
        state = State.model_validate(data)
    except ValidationError:
        message = "Invalid evidence schema"
        raise ValueError(message) from None
    _require(
        "Null field",
        condition=None not in state.model_dump(exclude_unset=True).values(),
    )
    return state


def architect(state: State) -> None:
    """Require a separately authored architecture contract."""
    _require("Writer is architect", condition=state.spec.writer != state.spec.architect)


def reviewer(state: State) -> str:
    """Verify coverage and return the version for an independent decision."""
    plan = _needed(state.plan, "plan")
    _require(
        "Plan AC mismatch", condition=plan.checks.keys() == state.spec.criteria.keys()
    )
    _require(
        "Tester is an author",
        condition=plan.tester not in (state.spec.writer, state.spec.architect),
    )
    documents = state.model_dump(include={"spec", "plan"})
    canonical = json.dumps(
        documents, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def _independent(state: State, actor: str) -> None:
    tester_id = _needed(state.plan, "plan").tester
    developers = _needed(state.developers, "developers")
    _require("Tester is a developer", condition=tester_id not in developers)
    _require(
        "Reviewer contributed to reviewed work",
        condition=actor
        not in (state.spec.writer, state.spec.architect, tester_id, *developers),
    )


def developer(state: State, version: str) -> None:
    """Check approval, participants and pre-fix evidence."""
    decision = _needed(state.approval, "approval")
    _independent(state, decision.reviewer)
    _require(
        "Rejected or outdated approval",
        condition=decision.approved and decision.version == version,
    )
    if state.spec.defect:
        red = _needed(state.red, "red")
        checks = _needed(state.plan, "plan").checks
        _require(
            "Regression test missing from plan",
            condition=any(item.test == red.test for item in checks.values()),
        )


def tester(state: State, version: str) -> None:
    """Require complete results for the reviewed documents and a new fix SHA."""
    report = _needed(state.report, "report")
    _require(
        "Report AC mismatch",
        condition=report.passed.keys() == state.spec.criteria.keys(),
    )
    _require("Outdated test report", condition=report.version == version)
    if state.spec.defect:
        _require(
            "Unchanged defect SHA",
            condition=report.sha != _needed(state.red, "red").sha,
        )


def integrator(state: State) -> None:
    """Match reported evidence to the submitted PR head without merging."""
    final = _needed(state.final, "final")
    _independent(state, final.reviewer)
    _require(
        "Review or CI not successful", condition=final.approved and final.ci_passed
    )
    _require(
        "Commit mismatch",
        condition=final.head
        == final.review_sha
        == final.ci_sha
        == _needed(state.report, "report").sha,
    )


def evaluate(role: str, data: object) -> dict[str, object]:
    """Run all checks up to the requested role, raising ValueError on refusal."""
    state = technical_writer(data)
    result: dict[str, object] = {"ok": True}
    if role == "technical-writer":
        return result
    architect(state)
    if role == "architect":
        return result
    version = reviewer(state)
    result["version"] = version
    if role == "reviewer":
        return result
    developer(state, version)
    if role == "developer":
        return result
    tester(state, version)
    if role == "tester":
        return result
    _require("Unknown role", condition=role == "integrator")
    integrator(state)
    return result
