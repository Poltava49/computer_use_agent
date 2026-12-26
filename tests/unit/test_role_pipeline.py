# Copyright 2026 Computer Use Agent contributors

import hashlib
import json

import pytest

from agents import evaluate

type State = dict[str, object]
HEAD = "a" * 40
BASE = "b" * 40


def _version(data: State) -> str:
    payload = {key: data[key] for key in ("spec", "plan")}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _example(mode: str = "standard", *, defect: bool = False) -> State:
    data: State = {
        "spec": {
            "issue": 1,
            "mode": mode,
            "defect": defect,
            "writer": "writer",
            "architect": "arch",
            "contract": "Модуль целого числа",
            "criteria": {"AC-01": "Отрицательное", "AC-02": "Ноль"},
        },
        "plan": {
            "tester": "qa",
            "checks": {
                "AC-01": {"input": "-2", "expected": "2", "test": "test_abs"},
                "AC-02": {"input": "0", "expected": "0", "test": "test_zero"},
            },
        },
    }
    version = _version(data)
    data.update(
        approval={"reviewer": "rev", "approved": True, "version": version},
        developers=["dev"],
        report={
            "sha": HEAD,
            "version": version,
            "passed": {"AC-01": "test_abs passed", "AC-02": "test_zero passed"},
        },
        final={
            "head": HEAD,
            "review_sha": HEAD,
            "ci_sha": HEAD,
            "approved": True,
            "ci_passed": True,
            "reviewer": "rev",
        },
    )
    if defect:
        data["red"] = {"test": "test_abs", "sha": BASE, "failure": "-2 instead of 2"}
    return data


def _change(data: State, path: str, replacement: object) -> None:
    *parents, field = path.split(".")
    for parent in parents:
        child = data[parent]
        assert isinstance(child, dict)
        data = child
    if replacement is None:
        del data[field]
    else:
        data[field] = replacement


@pytest.mark.parametrize("mode", ["lite", "standard", "critical"])
@pytest.mark.parametrize("defect", [True, False])
def test_ready(mode: str, *, defect: bool) -> None:
    data = _example(mode, defect=defect)
    result = evaluate("integrator", data)
    assert result["ok"] is True
    assert result["version"] == _version(data)


@pytest.mark.parametrize(
    ("role", "path", "replacement"),
    [
        ("technical-writer", "spec.criteria", {}),
        ("technical-writer", "spec.criteria", {"AC-1": "text"}),
        ("technical-writer", "spec.mode", "fast"),
        ("architect", "spec.contract", None),
        ("architect", "spec.architect", "writer"),
        ("reviewer", "plan", None),
        ("reviewer", "plan.checks.AC-02", None),
        ("reviewer", "plan.checks.AC-03", {"input": "1", "expected": "1", "test": "t"}),
        ("reviewer", "plan.checks.AC-01.expected", ""),
        ("reviewer", "plan.tester", "arch"),
        ("reviewer", "plan.tester", "writer"),
        ("developer", "approval", None),
        ("developer", "approval.approved", False),
        ("developer", "developers", []),
        ("developer", "developers", ["dev", "qa"]),
        ("developer", "red", None),
        ("developer", "red.failure", ""),
        ("developer", "red.test", "wrong"),
        ("tester", "report", None),
        ("tester", "report.sha", BASE),
        ("tester", "report.sha", HEAD[:-1]),
        ("tester", "report.version", "0" * 64),
        ("tester", "report.passed.AC-02", None),
        ("tester", "report.passed.AC-03", "ok"),
        ("integrator", "final", None),
        ("integrator", "final.approved", False),
        ("integrator", "final.ci_passed", False),
        ("integrator", "final.ci_passed", None),
        *(
            ("integrator", path, "c" * 40)
            for path in ("final.head", "final.ci_sha", "final.review_sha", "report.sha")
        ),
        *(
            (role, path, person)
            for role, path in (
                ("developer", "approval.reviewer"),
                ("integrator", "final.reviewer"),
            )
            for person in ("writer", "arch", "dev", "qa")
        ),
    ],
)
def test_blocked(role: str, path: str, replacement: object) -> None:
    data = _example(defect=True)
    _change(data, path, replacement)
    for stage in {role, "integrator"}:
        with pytest.raises(ValueError, match=r"\S"):
            evaluate(stage, data)


@pytest.mark.parametrize("path", ["spec.contract", "plan.checks.AC-01.expected"])
def test_changed_documents_require_new_review(path: str) -> None:
    data = _example()
    _change(data, path, "revised")
    with pytest.raises(ValueError, match=r"\S"):
        evaluate("developer", data)
    _change(data, "approval.version", _version(data))
    assert evaluate("developer", data)["ok"] is True
    with pytest.raises(ValueError, match=r"\S"):
        evaluate("tester", data)
