# Copyright 2026 Computer Use Agent contributors
"""One local preview and explicit consent for one retained native checkbox."""

import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Never
from uuid import uuid4

from computer_use_agent.execution import TargetChangedError
from computer_use_agent.selected_checkbox import Native, SelectedCheckboxSelection

_TTL = 10.0
_REASONS = frozenset(
    {
        "denied",
        "target_changed",
        "unsupported",
        "expired",
        "declined",
        "closed",
        "changed",
    }
)


class ReviewError(Exception):
    """Expose only a closed set of safe review failures."""

    def __init__(self, reason: str) -> None:
        """Reject arbitrary native diagnostics as public reasons."""
        if reason not in _REASONS:
            message = "invalid_review_reason"
            raise ValueError(message)
        super().__init__(reason)
        self._reason = reason

    @property
    def reason(self) -> str:
        """Return the safe failure code."""
        return self._reason


def _failure(reason: str) -> Never:
    raise ReviewError(reason)


@dataclass(frozen=True)
class ReviewPreview:
    """Immutable local challenge and minimal checked state."""

    challenge: str
    checked: bool
    writable: bool


class CheckboxReview:
    """Own one retained native capability until confirmation or cleanup."""

    def __init__(
        self, native: Native, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Bind existing native references without creating a write selection."""
        self._native = native
        self._clock = clock
        self._lock = threading.RLock()
        self._preview: ReviewPreview | None = None
        self._expires = 0.0
        self._owned = True
        self._closed = False

    @property
    def remaining_seconds(self) -> float:
        """Return remaining review time without extending the original deadline."""
        with self._lock:
            if self._preview is None or self._closed:
                return 0.0
            return max(0.0, self._expires - self._clock())

    def _reject(self, reason: str) -> Never:
        # Cleanup was attempted once; preserve the admission cause if it failed.
        with suppress(ReviewError):
            self.close()
        raise ReviewError(reason) from None

    def _live(self) -> None:
        if self._closed:
            self._reject("closed")

    def _time(self) -> None:
        if self._clock() >= self._expires:
            self._reject("expired")

    def _identity(self) -> None:
        if self._native.trusted() is not True:
            _failure("denied")
        if self._native.matches() is not True:
            _failure("unsupported")

    def _read(self) -> bool:
        try:
            self._identity()
            if self._native.settable() is not True:
                _failure("unsupported")
            value = self._native.read_value()
            self._identity()
            if type(value) is not bool:
                _failure("unsupported")
        except TargetChangedError:
            self._reject("target_changed")
        except ReviewError as error:
            self._reject(error.reason)
        except Exception:  # noqa: BLE001 -- never propagate native diagnostics.
            self._reject("unsupported")
        return value

    def preview(self) -> ReviewPreview:
        """Read once under a ten-second deadline starting before native access."""
        with self._lock:
            self._live()
            if self._preview is not None:
                self._reject("closed")
            self._expires = self._clock() + _TTL
            checked = self._read()
            self._time()
            self._preview = ReviewPreview(str(uuid4()), checked, writable=True)
            return self._preview

    def confirm(self, reply: str) -> SelectedCheckboxSelection:
        """Consume one exact challenge and hand off the same native references."""
        with self._lock:
            self._live()
            preview = self._preview
            if preview is None:
                self._reject("closed")
            self._time()
            if type(reply) is not str or reply != f"CONFIRM {preview.challenge}":
                self._reject("declined")
            checked = self._read()
            self._time()
            if checked is not preview.checked:
                self._reject("changed")
            selection = SelectedCheckboxSelection(self._native, consent=True)
            self._owned = False
            self._closed = True
            self._preview = None
            return selection

    def close(self) -> None:
        """Release references once unless ownership was handed to the session."""
        with self._lock:
            self._closed = True
            self._preview = None
            if not self._owned:
                return
            self._owned = False
            try:
                self._native.close()
            except Exception:  # noqa: BLE001 -- cleanup must not disclose native errors.
                reason = "unsupported"
                raise ReviewError(reason) from None
