# Copyright 2026 Computer Use Agent contributors
"""Validate and orchestrate one explicitly authorized candidate installation."""

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol, cast

IDENTITY = "762EFEC5296318917D5BEFFA635A1367C69C7460"
BUNDLE_ID = "org.computer-use-agent.samantha-voice-trial"
BUDGET_SECONDS = 180.0
_MAX_REQUEST_BYTES = 16 * 1024 * 1024
_MAX_PAYLOAD_FILES = 4096
_PAIR_SIZE = 2
_INVALID = "invalid"
_CANCELLED = "cancelled"
_TIMEOUT = "timeout"
_UNAVAILABLE = "unavailable"
_CHANGED = "changed"
_POSTCONDITION = "postcondition"
_SHA = re.compile(r"[0-9a-f]{40}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_CATEGORIES = frozenset(
    {
        "invalid",
        "changed",
        "unavailable",
        "timeout",
        "command_failed",
        "atomic_result",
        "postcondition",
        "cancelled",
    }
)


class InstallError(Exception):
    """Carry a closed category without copying an OS or command error."""

    def __init__(self, category: str) -> None:
        """Reject arbitrary error text at the port boundary."""
        if not isinstance(category, str) or category not in _CATEGORIES:
            message = "Invalid install error category."
            raise ValueError(message)
        self.category = category
        super().__init__(category)


@dataclass(frozen=True)
class InstallRequest:
    """Bind an immutable operation to reviewed source and exact payloads."""

    candidate: Path
    target: Path
    source_sha: str
    review_sha: str
    ci_sha: str
    candidate_digest: str
    installed_digest: str | None
    payload_hashes: tuple[tuple[str, str], ...]
    python_path: Path
    python_digest: str
    attempt: Path


@dataclass(frozen=True)
class InstallResult:
    """Describe verified installation or the precise uncertainty boundary."""

    status: str
    phase: str
    error: str | None
    staging: Path | None
    backup: Path | None
    signed_digest: str | None


class InstallPort(Protocol):
    """Separate the fixed OS procedure from its pure decision sequence."""

    def validate(self, request: InstallRequest, deadline: float) -> None:
        """Check source, paths, runtime, manifest and initial ad hoc signature."""
        ...

    def snapshot(self, path: Path, deadline: float) -> str | None:
        """Return a bounded complete bundle digest, or confirmed absence."""
        ...

    def running(self, deadline: float) -> bool:
        """Return running status; raise on unavailable or ambiguous evidence."""
        ...

    def claim_attempt(self, marker: Path, deadline: float) -> None:
        """Exclusively persist the attempt before signing or replacement."""
        ...

    def stage(self, candidate: Path, target: Path, deadline: float) -> Path:
        """Create and verify an owned sibling already named as the backup."""
        ...

    def sign(self, stage: Path, deadline: float) -> None:
        """Sign only the owned stage once with the fixed existing identity."""
        ...

    def verify(self, stage: Path, deadline: float) -> str:
        """Verify strict leaf, automatic DR and payload; return full digest."""
        ...

    def atomic_replace(
        self,
        stage: Path,
        target: Path,
        replacing: bool,  # noqa: FBT001 - The accepted port ABI is positional.
        deadline: float,
        # Frozen port ABI uses a positional replacement flag.
    ) -> None:
        """Dispatch one swap or an exclusive first-install rename."""
        ...

    def discard(self, stage: Path, deadline: float) -> None:
        """Discard only a proven owned stage before atomic dispatch."""
        ...


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InstallError(_INVALID)
        result[key] = value
    return result


def _valid_string(value: object) -> bool:
    return isinstance(value, str) and bool(value) and value.strip() == value


def _path(value: object) -> Path:
    if not _valid_string(value) or "\0" in cast("str", value):
        raise InstallError(_INVALID)
    path = Path(cast("str", value))
    if not path.is_absolute():
        raise InstallError(_INVALID)
    return path


def _validate_request(request: InstallRequest) -> None:
    if type(request) is not InstallRequest:
        raise InstallError(_INVALID)
    _validate_digests(request)
    for path in (
        request.candidate,
        request.target,
        request.python_path,
        request.attempt,
    ):
        if not isinstance(path, Path) or not path.is_absolute() or "\0" in str(path):
            raise InstallError(_INVALID)
    if request.candidate == request.target:
        raise InstallError(_INVALID)
    _validate_payload(request.payload_hashes)


def _validate_digests(request: InstallRequest) -> None:
    for value in (request.source_sha, request.review_sha, request.ci_sha):
        if not isinstance(value, str) or _SHA.fullmatch(value) is None:
            raise InstallError(_INVALID)
    if request.source_sha != request.review_sha or request.source_sha != request.ci_sha:
        raise InstallError(_INVALID)
    for digest in (request.candidate_digest, request.python_digest):
        if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
            raise InstallError(_INVALID)
    if request.installed_digest is not None and (
        not isinstance(request.installed_digest, str)
        or _DIGEST.fullmatch(request.installed_digest) is None
    ):
        raise InstallError(_INVALID)


def _validate_payload(payload: tuple[tuple[str, str], ...]) -> None:
    if not isinstance(payload, tuple) or not 1 <= len(payload) <= _MAX_PAYLOAD_FILES:
        raise InstallError(_INVALID)
    seen: set[str] = set()
    for pair in payload:
        if not isinstance(pair, tuple) or len(pair) != _PAIR_SIZE:
            raise InstallError(_INVALID)
        name, digest = pair
        if not _valid_string(name) or "\0" in name:
            raise InstallError(_INVALID)
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or str(path) != name
            or name == "."
            or ".." in path.parts
            or name in seen
        ):
            raise InstallError(_INVALID)
        if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
            raise InstallError(_INVALID)
        seen.add(name)


def decode_request(data: bytes) -> InstallRequest:
    """Decode only the closed request schema with duplicate-key rejection."""
    if not isinstance(data, bytes) or len(data) > _MAX_REQUEST_BYTES:
        raise InstallError(_INVALID)
    try:
        document: object = json.loads(data, object_pairs_hook=_pairs)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise InstallError(_INVALID) from None
    keys = set(InstallRequest.__dataclass_fields__)
    if not isinstance(document, dict) or set(document) != keys:
        raise InstallError(_INVALID)
    payload = document["payload_hashes"]
    if not isinstance(payload, dict) or not all(
        isinstance(name, str) and isinstance(digest, str)
        for name, digest in payload.items()
    ):
        raise InstallError(_INVALID)
    request = InstallRequest(
        candidate=_path(document["candidate"]),
        target=_path(document["target"]),
        source_sha=document["source_sha"],
        review_sha=document["review_sha"],
        ci_sha=document["ci_sha"],
        candidate_digest=document["candidate_digest"],
        installed_digest=document["installed_digest"],
        payload_hashes=tuple(sorted(payload.items())),
        python_path=_path(document["python_path"]),
        python_digest=document["python_digest"],
        attempt=_path(document["attempt"]),
    )
    _validate_request(request)
    return request


def _unparenthesize(value: str) -> str:
    while value.startswith("(") and value.endswith(")"):
        depth = 0
        for index, character in enumerate(value):
            depth += (character == "(") - (character == ")")
            if depth == 0 and index != len(value) - 1:
                return value
            if depth < 0:
                return value
        if depth:
            return value
        value = value[1:-1].strip()
    return value


def dr_is_bound(requirement: str) -> bool:
    """Recognize the complete fixed self-signed DR, never an unbound OR arm."""
    if not isinstance(requirement, str) or not requirement.isascii():
        return False
    value = _unparenthesize(requirement.strip())
    parts = re.split(r"\s+and\s+", value)
    if len(parts) != _PAIR_SIZE:
        return False
    identifier, binding = (_unparenthesize(part.strip()) for part in parts)
    expected = rf'identifier\s+"{re.escape(BUNDLE_ID)}"'
    certificate = (
        r"(?:certificate\s+(?:leaf|0|root)\s*=|anchor(?:\s*=\s*|\s+))"
        rf'\s*H"(?i:{IDENTITY})"'
    )
    return (
        re.fullmatch(expected, identifier) is not None
        and re.fullmatch(certificate, binding) is not None
    )


class _RunningRejectedError(InstallError):
    """Distinguish confirmed running from an unavailable running check."""


@dataclass
class _Operation:
    request: InstallRequest
    port: InstallPort
    cancelled: Callable[[], bool]
    now: Callable[[], float]
    deadline: float = 0.0
    phase: str = "validate"
    staging: Path | None = None
    signed_digest: str | None = None
    dispatched: bool = False

    def _guard(self) -> None:
        if self.cancelled():
            raise InstallError(_CANCELLED)
        current = self.now()
        if not math.isfinite(current) or not math.isfinite(self.deadline):
            raise InstallError(_UNAVAILABLE)
        if current >= self.deadline:
            raise InstallError(_TIMEOUT)

    def _call[T](self, phase: str, action: Callable[[], T]) -> T:
        self.phase = phase
        self._guard()
        value = action()
        self._guard()
        return value

    def _running(self) -> None:
        if self.port.running(self.deadline):
            raise _RunningRejectedError(_UNAVAILABLE)

    def _unchanged(self, path: Path, expected: str | None) -> None:
        if self.port.snapshot(path, self.deadline) != expected:
            raise InstallError(_CHANGED)

    def _stage(self) -> None:
        path = self.port.stage(
            self.request.candidate, self.request.target, self.deadline
        )
        if (
            not isinstance(path, Path)
            or path.parent != self.request.target.parent
            or path in (self.request.candidate, self.request.target)
        ):
            raise InstallError(_INVALID)
        # Retain ownership before a cancellation immediately following stage().
        self.staging = path
        self._guard()
        self._unchanged(path, self.request.candidate_digest)

    def _prepare(self) -> None:
        request = self.request
        self._call("validate", lambda: self.port.validate(request, self.deadline))
        self._call(
            "candidate",
            lambda: self._unchanged(request.candidate, request.candidate_digest),
        )
        self._call(
            "old_target",
            lambda: self._unchanged(request.target, request.installed_digest),
        )
        self._call("running", self._running)
        self._call(
            "attempt", lambda: self.port.claim_attempt(request.attempt, self.deadline)
        )
        self._call("stage", self._stage)
        self._call(
            "sign", lambda: self.port.sign(cast("Path", self.staging), self.deadline)
        )
        digest = self._call(
            "verify",
            lambda: self.port.verify(cast("Path", self.staging), self.deadline),
        )
        if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
            raise InstallError(_POSTCONDITION)
        self.signed_digest = digest
        self._call(
            "precommit",
            lambda: self._unchanged(request.target, request.installed_digest),
        )
        self._call("precommit", self._running)

    def _replace(self) -> None:
        self.phase = "swap"
        self._guard()
        # Once the call is dispatched, even an exception cannot prove no effect.
        self.dispatched = True
        self.port.atomic_replace(
            cast("Path", self.staging),
            self.request.target,
            self.request.installed_digest is not None,
            self.deadline,
        )
        self._guard()

    def _postcheck(self) -> None:
        request = self.request
        digest = self._call(
            "postcheck", lambda: self.port.snapshot(request.target, self.deadline)
        )
        if digest != self.signed_digest:
            raise InstallError(_POSTCONDITION)
        verified = self._call(
            "postcheck", lambda: self.port.verify(request.target, self.deadline)
        )
        if verified != self.signed_digest:
            raise InstallError(_POSTCONDITION)
        if request.installed_digest is not None:
            backup = self._call(
                "postcheck",
                lambda: self.port.snapshot(cast("Path", self.staging), self.deadline),
            )
            if backup != request.installed_digest:
                raise InstallError(_POSTCONDITION)
        candidate = self._call(
            "postcheck", lambda: self.port.snapshot(request.candidate, self.deadline)
        )
        if candidate != request.candidate_digest:
            raise InstallError(_POSTCONDITION)
        if request.installed_digest is None:
            self.staging = None

    def _result(self, status: str, error: str | None) -> InstallResult:
        backup = (
            self.staging
            if self.dispatched and self.request.installed_digest is not None
            else None
        )
        return InstallResult(
            status, self.phase, error, self.staging, backup, self.signed_digest
        )

    def _failure(self, category: str, *, running: bool = False) -> InstallResult:
        if self.dispatched:
            return self._result("unknown", category)
        if category == "cancelled":
            status = "cancelled"
        elif running or category in {"invalid", "changed"}:
            status = "rejected"
        else:
            status = "failed"
        if self.staging is not None:
            try:
                self.port.discard(self.staging, self.deadline)
            except (Exception, KeyboardInterrupt):  # noqa: BLE001
                # The first failure and the retained stage remain explicit.
                return self._result(status, category)
            self.staging = None
        return self._result(status, category)

    def run(self) -> InstallResult:
        try:
            _validate_request(self.request)
            self.deadline = self.now() + BUDGET_SECONDS
            self._prepare()
            self._replace()
            self._postcheck()
        except _RunningRejectedError as error:
            return self._failure(error.category, running=True)
        except InstallError as error:
            return self._failure(error.category)
        except KeyboardInterrupt:
            return self._failure("cancelled")
        except Exception:  # noqa: BLE001
            # The public boundary never copies an untrusted OS/port exception.
            return self._failure("unavailable")
        return self._result("installed", None)


def install(
    request: InstallRequest,
    port: InstallPort,
    cancelled: Callable[[], bool],
    now: Callable[[], float],
) -> InstallResult:
    """Execute a single bounded attempt; no retry or automatic rollback exists."""
    return _Operation(request, port, cancelled, now).run()
