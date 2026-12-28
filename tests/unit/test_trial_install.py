# Copyright 2026 Computer Use Agent contributors
"""Exercise install ordering and unknown outcomes with fake ports and clocks."""

import json
from collections import Counter
from pathlib import Path
from typing import override

import pytest

from computer_use_agent.trial_install import (
    BUNDLE_ID,
    IDENTITY,
    InstallError,
    InstallPort,
    InstallRequest,
    InstallResult,
    decode_request,
    dr_is_bound,
    install,
)

SHA = "a" * 40
DIGEST = "b" * 64
OLD = "c" * 64
SIGNED = "d" * 64
BAD = "e" * 64
GLOBAL_DEADLINE = 180.0


def request(*, replacing: bool = True) -> InstallRequest:
    return InstallRequest(
        candidate=Path("/owned/Candidate.app"),
        target=Path("/owned/Applications/Samantha Voice Trial.app"),
        source_sha=SHA,
        review_sha=SHA,
        ci_sha=SHA,
        candidate_digest=DIGEST,
        installed_digest=OLD if replacing else None,
        payload_hashes=(("Contents/Resources/codex_plan.py", DIGEST),),
        python_path=Path("/owned/stable-python"),
        python_digest=DIGEST,
        attempt=Path("/owned/artifacts/attempt.json"),
    )


class FakePort(InstallPort):
    def __init__(self, value: InstallRequest) -> None:
        self.request = value
        self.stage_path = value.target.parent / ".owned-backup.app"
        self.files = {value.candidate: DIGEST}
        if value.installed_digest is not None:
            self.files[value.target] = value.installed_digest
        self.calls: Counter[str] = Counter()
        self.deadlines: list[float] = []
        self.attempts: set[Path] = set()
        self.fault: tuple[str, int, str] | None = None
        self.running_values = [False, False]
        self.after_atomic_error = False
        self.change_old_after_verify = False
        self.change_source_after_atomic = False
        self.corrupt_backup = False
        self.stage_digest = DIGEST

    def record(self, operation: str, deadline: float) -> None:
        self.calls[operation] += 1
        self.deadlines.append(deadline)
        if self.fault is not None:
            name, count, category = self.fault
            if operation == name and self.calls[name] == count:
                if category == "exception":
                    msg = "PRIVATE_SYNTHETIC_COMMAND_CANARY"
                    raise RuntimeError(msg)
                raise InstallError(category)

    def validate(self, value: InstallRequest, deadline: float) -> None:
        self.record("validate", deadline)
        assert value == self.request

    def snapshot(self, path: Path, deadline: float) -> str | None:
        self.record("snapshot:" + str(path), deadline)
        return self.files.get(path)

    def running(self, deadline: float) -> bool:
        self.record("running", deadline)
        return self.running_values[min(self.calls["running"] - 1, 1)]

    def claim_attempt(self, marker: Path, deadline: float) -> None:
        self.record("attempt", deadline)
        if marker in self.attempts:
            msg = "invalid"
            raise InstallError(msg)
        self.attempts.add(marker)

    def stage(self, candidate: Path, target: Path, deadline: float) -> Path:
        self.record("stage", deadline)
        assert candidate == self.request.candidate
        assert target == self.request.target
        self.files[self.stage_path] = self.stage_digest
        return self.stage_path

    def sign(self, stage: Path, deadline: float) -> None:
        self.record("sign", deadline)
        self.files[stage] = SIGNED

    def verify(self, path: Path, deadline: float) -> str:
        self.record("verify", deadline)
        digest = self.files[path]
        if path == self.stage_path and self.change_old_after_verify:
            self.files[self.request.target] = BAD
        return digest

    @override
    def atomic_replace(
        self, stage: Path, target: Path, replacing: bool, deadline: float
    ) -> None:
        self.record("atomic", deadline)
        if replacing:
            self.files[stage], self.files[target] = (
                self.files[target],
                self.files[stage],
            )
        else:
            self.files[target] = self.files.pop(stage)
        if self.corrupt_backup and replacing:
            self.files[stage] = BAD
        if self.change_source_after_atomic:
            self.files[self.request.candidate] = BAD
        if self.after_atomic_error:
            msg = "atomic_result"
            raise InstallError(msg)

    def discard(self, stage: Path, deadline: float) -> None:
        self.record("discard", deadline)
        self.files.pop(stage, None)


def execute(value: InstallRequest, port: FakePort) -> InstallResult:
    return install(value, port, lambda: False, lambda: 0.0)


@pytest.mark.parametrize("replacing", [True, False])
def test_verified_install_and_backup(*, replacing: bool) -> None:
    value = request(replacing=replacing)
    port = FakePort(value)
    result = execute(value, port)
    assert result.status == "installed"
    assert result.error is None
    assert port.files[value.target] == SIGNED
    assert port.files[value.candidate] == DIGEST
    assert result.signed_digest == SIGNED
    assert port.calls["sign"] == port.calls["atomic"] == 1
    assert port.calls["discard"] == 0
    assert value.attempt in port.attempts
    assert all(deadline == GLOBAL_DEADLINE for deadline in port.deadlines)
    if replacing:
        assert result.backup == port.stage_path
        assert port.files[result.backup] == OLD
    else:
        assert result.backup is None
        assert port.stage_path not in port.files


@pytest.mark.parametrize("category", ["invalid", "changed", "unavailable", "timeout"])
def test_validation_failure_never_signs_or_swaps(category: str) -> None:
    value = request()
    port = FakePort(value)
    port.fault = ("validate", 1, category)
    result = execute(value, port)
    assert result.status == (
        "rejected" if category in {"invalid", "changed"} else "failed"
    )
    assert result.phase == "validate"
    assert result.error == category
    assert port.files[value.target] == OLD
    assert port.calls["sign"] == port.calls["atomic"] == 0


@pytest.mark.parametrize("operation", ["stage", "sign", "verify"])
@pytest.mark.parametrize("category", ["command_failed", "timeout", "exception"])
def test_fault_before_dispatch_preserves_target(operation: str, category: str) -> None:
    value = request()
    port = FakePort(value)
    port.fault = (operation, 1, category)
    result = execute(value, port)
    assert result.status == "failed"
    assert result.error == ("unavailable" if category == "exception" else category)
    assert port.files[value.target] == OLD
    assert port.calls["atomic"] == 0
    assert port.calls["sign"] <= 1
    assert "PRIVATE_SYNTHETIC_COMMAND_CANARY" not in str(result)
    assert value.attempt in port.attempts


def test_changed_old_during_precommit_stops_before_swap() -> None:
    value = request()
    port = FakePort(value)
    port.change_old_after_verify = True
    result = execute(value, port)
    assert result.status == "rejected"
    assert result.error == "changed"
    assert port.calls["atomic"] == 0
    assert port.files[value.target] == BAD


@pytest.mark.parametrize("late", [False, True])
def test_running_check_refuses_before_swap(*, late: bool) -> None:
    value = request()
    port = FakePort(value)
    port.running_values = [False, True] if late else [True, True]
    result = execute(value, port)
    assert result.status == "rejected"
    assert result.error == "unavailable"
    assert port.calls["atomic"] == 0
    assert port.files[value.target] == OLD


def test_stage_copy_mismatch_never_signs() -> None:
    value = request()
    port = FakePort(value)
    port.stage_digest = BAD
    result = execute(value, port)
    assert result.status == "rejected"
    assert result.error == "changed"
    assert port.calls["sign"] == port.calls["atomic"] == 0


@pytest.mark.parametrize("after", ["validate", "stage", "sign"])
def test_cancel_before_dispatch_keeps_target(after: str) -> None:
    value = request()
    port = FakePort(value)
    result = install(value, port, lambda: port.calls[after] > 0, lambda: 0.0)
    assert result.status == "cancelled"
    assert result.error == "cancelled"
    assert port.calls["atomic"] == 0
    assert port.files[value.target] == OLD


@pytest.mark.parametrize(
    "kind", ["atomic_error", "verify_error", "backup", "source", "cancel"]
)
def test_after_dispatch_failure_is_unknown_without_retry_or_discard(kind: str) -> None:
    value = request()
    port = FakePort(value)
    port.after_atomic_error = kind == "atomic_error"
    port.corrupt_backup = kind == "backup"
    port.change_source_after_atomic = kind == "source"
    if kind in {"verify_error", "cancel"}:
        port.fault = ("verify", 2, "unavailable")
    result = install(
        value, port, lambda: kind == "cancel" and port.calls["atomic"] > 0, lambda: 0.0
    )
    assert result.status == "unknown"
    assert port.calls["sign"] == port.calls["atomic"] == 1
    assert port.calls["discard"] == 0
    assert value.attempt in port.attempts
    assert port.stage_path in port.files
    assert result.staging == port.stage_path


def test_existing_attempt_cannot_repeat_side_effects() -> None:
    value = request()
    port = FakePort(value)
    port.attempts.add(value.attempt)
    result = execute(value, port)
    assert result.status == "rejected"
    assert result.error == "invalid"
    assert port.calls["sign"] == port.calls["atomic"] == 0
    assert port.files[value.target] == OLD


def test_changed_candidate_refuses_before_sign() -> None:
    value = request()
    port = FakePort(value)
    port.files[value.candidate] = BAD
    result = execute(value, port)
    assert result.status == "rejected"
    assert result.error == "changed"
    assert port.calls["sign"] == port.calls["atomic"] == 0


def test_unexpected_old_target_refuses_first_install() -> None:
    value = request(replacing=False)
    port = FakePort(value)
    port.files[value.target] = BAD
    result = execute(value, port)
    assert result.status == "rejected"
    assert result.error == "changed"
    assert port.calls["sign"] == port.calls["atomic"] == 0


def test_dr_rejects_missing_anchor_separator() -> None:
    malformed = f'identifier "{BUNDLE_ID}" and anchorH"{IDENTITY}"'
    assert dr_is_bound(malformed) is False


def encoded_request() -> dict[str, object]:
    value = request()
    return {
        "candidate": str(value.candidate),
        "target": str(value.target),
        "source_sha": SHA,
        "review_sha": SHA,
        "ci_sha": SHA,
        "candidate_digest": DIGEST,
        "installed_digest": OLD,
        "payload_hashes": dict(value.payload_hashes),
        "python_path": str(value.python_path),
        "python_digest": DIGEST,
        "attempt": str(value.attempt),
    }


def test_decode_roundtrip_and_closed_types() -> None:
    raw = encoded_request()
    assert decode_request(json.dumps(raw).encode()) == request()
    for key, value in [
        ("extra", True),
        ("candidate", "relative"),
        ("source_sha", True),
        ("ci_sha", "f" * 40),
        ("candidate_digest", 42),
        ("payload_hashes", {"../outside": DIGEST}),
        ("python_path", 0),
        ("installed_digest", "short"),
    ]:
        broken = {**raw, key: value}
        with pytest.raises(InstallError):
            decode_request(json.dumps(broken).encode())
    for key in raw:
        broken = {name: value for name, value in raw.items() if name != key}
        with pytest.raises(InstallError):
            decode_request(json.dumps(broken).encode())
    duplicate = json.dumps(raw)[:-1] + ',"source_sha":"' + SHA + '"}'
    for data in [duplicate.encode(), b"\xff", b"[]", b"null", b""]:
        with pytest.raises(InstallError):
            decode_request(data)


@pytest.mark.parametrize(
    "binding",
    [
        "certificate root =",
        "certificate leaf =",
        "certificate 0 =",
        "anchor",
        "anchor=",
    ],
)
def test_only_complete_fixed_dr_is_accepted(binding: str) -> None:
    good = f'identifier "{BUNDLE_ID}" and {binding} H"{IDENTITY}"'
    assert dr_is_bound(good)
    for bad in [
        good + " or true",
        good + " garbage",
        good.replace(IDENTITY, "F" * 40),
        f'identifier "{BUNDLE_ID}"',
        good.replace(BUNDLE_ID, "other.app"),
        f'identifier "{BUNDLE_ID}" and true',
        "\x00" + good,
    ]:
        assert dr_is_bound(bad) is False
