# Copyright 2026 Computer Use Agent contributors
from dataclasses import FrozenInstanceError
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest

from computer_use_agent.checkbox_review import CheckboxReview, ReviewError
from computer_use_agent.execution import TargetChangedError

if TYPE_CHECKING:
    from collections.abc import Callable


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Native:
    def __init__(self) -> None:
        self.value: object = False
        self.permission = self.match = self.writable = True
        self.closes = self.writes = 0
        self.hook: Callable[[str], None] = lambda _name: None

    def trusted(self) -> bool:
        self.hook("trusted")
        return self.permission

    def matches(self) -> bool:
        self.hook("matches")
        return self.match

    def settable(self) -> bool:
        self.hook("settable")
        return self.writable

    def read_value(self) -> object:
        self.hook("read_value")
        return self.value

    def set_value(self, *, desired: bool) -> None:
        self.writes += 1

    def close(self) -> None:
        self.closes += 1


def attempt(review: CheckboxReview, challenge: str | None) -> None:
    if challenge is None:
        review.preview()
    else:
        review.confirm(f"CONFIRM {challenge}")


def test_preview_and_same_native_handoff() -> None:
    native, clock = Native(), Clock()
    review = CheckboxReview(native, clock=clock)
    assert review.remaining_seconds == 0
    preview = review.preview()
    assert UUID(preview.challenge).version == 4  # noqa: PLR2004 -- UUID contract.
    assert preview.checked is False
    assert preview.writable is True
    with pytest.raises(FrozenInstanceError):
        preview.checked = True  # type: ignore[misc]
    selection = review.confirm(f"CONFIRM {preview.challenge}")
    assert selection.native is native
    assert selection.allowed()
    review.close()
    assert native.closes == 0
    selection.close()
    assert native.closes == 1
    assert native.writes == 0
    with pytest.raises(ReviewError, match="closed"):
        review.confirm(f"CONFIRM {preview.challenge}")
    assert native.closes == 1


@pytest.mark.parametrize(
    "reply", ["", "NO", "CONFIRM foreign", "CONFIRM {id} ", "CONFIRM {id}\n"]
)
def test_one_reply_declines_and_closes(reply: str) -> None:
    native = Native()
    review = CheckboxReview(native)
    preview = review.preview()
    with pytest.raises(ReviewError, match="declined"):
        review.confirm(reply.replace("{id}", preview.challenge))
    review.close()
    assert native.closes == 1
    assert native.writes == 0
    with pytest.raises(ReviewError, match="closed"):
        review.preview()


@pytest.mark.parametrize("stage", ["preview", "confirm"])
@pytest.mark.parametrize("operation", ["trusted", "matches", "settable", "read_value"])
def test_native_exceptions_are_sanitized(stage: str, operation: str) -> None:
    native = Native()
    review = CheckboxReview(native)
    preview = review.preview() if stage == "confirm" else None

    def fail(name: str) -> None:
        if name == operation:
            message = "SECRET title path"
            raise RuntimeError(message)

    native.hook = fail
    with pytest.raises(ReviewError) as error:
        attempt(review, preview.challenge if preview is not None else None)
    assert error.value.reason == "unsupported"
    assert "SECRET" not in str(error.value)
    assert error.value.__suppress_context__
    review.close()
    assert native.closes == 1
    assert native.writes == 0


@pytest.mark.parametrize("stage", ["preview", "confirm"])
@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("permission", "denied"),
        ("match", "unsupported"),
        ("writable", "unsupported"),
        ("value", "unsupported"),
        ("identity", "target_changed"),
    ],
)
def test_read_admission_failures(stage: str, fault: str, reason: str) -> None:
    native = Native()
    review = CheckboxReview(native)
    preview = review.preview() if stage == "confirm" else None
    if fault == "value":
        native.value = 1
    elif fault == "identity":

        def changed(_name: str) -> None:
            raise TargetChangedError

        native.hook = changed
    else:
        setattr(native, fault, False)
    with pytest.raises(ReviewError) as error:
        attempt(review, preview.challenge if preview is not None else None)
    assert error.value.reason == reason
    assert native.closes == 1
    assert native.writes == 0


def test_changed_value_closes_without_write() -> None:
    native = Native()
    review = CheckboxReview(native)
    preview = review.preview()
    native.value = True
    with pytest.raises(ReviewError, match="changed"):
        review.confirm(f"CONFIRM {preview.challenge}")
    assert native.closes == 1
    assert native.writes == 0


@pytest.mark.parametrize("stage", ["preview", "confirm"])
def test_expiry_counts_native_time_and_exact_boundary(stage: str) -> None:
    native, clock = Native(), Clock()
    review = CheckboxReview(native, clock=clock)
    preview = review.preview() if stage == "confirm" else None

    def consume(_name: str) -> None:
        clock.now = 10.0

    native.hook = consume
    with pytest.raises(ReviewError, match="expired"):
        attempt(review, preview.challenge if preview is not None else None)
    assert native.closes == 1
    assert review.remaining_seconds == 0


def test_expired_reply_and_repeated_preview_do_not_refresh_ttl() -> None:
    native, clock = Native(), Clock()
    review = CheckboxReview(native, clock=clock)
    preview = review.preview()
    clock.now = 10.0
    with pytest.raises(ReviewError, match="expired"):
        review.confirm(f"CONFIRM {preview.challenge}")
    assert native.closes == 1
    other = CheckboxReview(Native(), clock=clock)
    other.preview()
    with pytest.raises(ReviewError, match="closed"):
        other.preview()
    assert other.remaining_seconds == 0


def test_foreign_challenge_never_creates_write_selection() -> None:
    native = Native()
    review = CheckboxReview(native)
    review.preview()
    with pytest.raises(ReviewError, match="declined"):
        review.confirm(f"CONFIRM {uuid4()}")
    assert native.closes == 1
    assert native.writes == 0


def test_preview_never_constructs_write_selection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from computer_use_agent import checkbox_review  # noqa: PLC0415 -- boundary spy.

    def forbidden(*_args: object, **_kwargs: object) -> None:
        message = "write_selection_before_consent"
        raise AssertionError(message)

    monkeypatch.setattr(checkbox_review, "SelectedCheckboxSelection", forbidden)
    native = Native()
    review = CheckboxReview(native)
    review.preview()
    review.close()
    assert native.writes == 0
    assert native.closes == 1


@pytest.mark.parametrize(
    ("fault", "reason"), [("permission", "denied"), ("match", "unsupported")]
)
def test_post_read_identity_and_permission_checks(fault: str, reason: str) -> None:
    native = Native()

    def change(name: str) -> None:
        if name == "read_value":
            setattr(native, fault, False)

    native.hook = change
    review = CheckboxReview(native)
    with pytest.raises(ReviewError) as error:
        review.preview()
    assert error.value.reason == reason
    assert native.closes == 1
    assert native.writes == 0


@pytest.mark.parametrize("value", [None, 0, 1, 1.0, "true"])
def test_only_strict_boolean_is_published(value: object) -> None:
    native = Native()
    native.value = value
    review = CheckboxReview(native)
    with pytest.raises(ReviewError, match="unsupported"):
        review.preview()
    assert native.closes == 1


def test_cleanup_error_is_safe_and_not_retried() -> None:
    class FailingNative(Native):
        def close(self) -> None:
            super().close()
            message = "SECRET"
            raise RuntimeError(message)

    native = FailingNative()
    review = CheckboxReview(native)
    with pytest.raises(ReviewError, match="unsupported") as error:
        review.close()
    assert "SECRET" not in str(error.value)
    review.close()
    assert native.closes == 1


def test_confirm_without_preview_and_invalid_error_reason() -> None:
    native = Native()
    review = CheckboxReview(native)
    with pytest.raises(ReviewError, match="closed"):
        review.confirm("CONFIRM unused")
    review.close()
    assert native.closes == 1
    with pytest.raises(ValueError, match="invalid_review_reason"):
        ReviewError("SECRET")
