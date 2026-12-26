# Copyright 2026 Computer Use Agent contributors

"""Strict, closed evidence records for a single issue."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _text(value: str) -> str:
    if not value or value.strip() != value:
        message = "Expected nonempty UTF-8 text without outer whitespace"
        raise ValueError(message)
    value.encode("utf-8")
    return value


Text = Annotated[str, AfterValidator(_text)]
Actor = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*$")]
Criterion = Annotated[str, Field(pattern=r"^AC-[0-9]{2,}$")]
Commit = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
Version = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Record(BaseModel):
    """Reject implicit conversions and unexpected fields."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Specification(Record):
    """Describe the expected behavior and task scope."""

    issue: Annotated[int, Field(gt=0)]
    mode: Literal["lite", "standard", "critical"]
    defect: bool
    writer: Actor
    architect: Actor
    contract: Text
    criteria: Annotated[dict[Criterion, Text], Field(min_length=1)]


class Check(Record):
    """Bind a test and an expected outcome to an input."""

    input: Text
    expected: Text
    test: Text


class Plan(Record):
    """Map each criterion to its check."""

    tester: Actor
    checks: dict[Criterion, Check]


class Approval(Record):
    """Identify the reviewed document pair."""

    reviewer: Actor
    version: Version
    approved: bool


class Regression(Record):
    """Describe the original failure before a fix."""

    test: Text
    sha: Commit
    failure: Text


class Report(Record):
    """Record successful checks on an immutable revision."""

    sha: Commit
    version: Version
    passed: dict[Criterion, Text]


class Final(Record):
    """Record the independently verified review and CI evidence."""

    head: Commit
    review_sha: Commit
    ci_sha: Commit
    reviewer: Actor
    approved: bool
    ci_passed: bool


class State(Record):
    """Allow omission of evidence collected by later stages."""

    spec: Specification
    plan: Plan | None = None
    approval: Approval | None = None
    developers: Annotated[list[Actor], Field(min_length=1)] | None = None
    red: Regression | None = None
    report: Report | None = None
    final: Final | None = None
