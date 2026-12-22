# Copyright 2026 Computer Use Agent contributors
"""Strict local display records, never MCP capabilities."""

from dataclasses import dataclass

_LABEL_LIMIT = 64


def _validate(number: int, label: str, *, maximum: int, minimum: int) -> None:
    if (
        type(number) is not int
        or not minimum <= number <= maximum
        or type(label) is not str
        or not 1 <= len(label) <= _LABEL_LIMIT
    ):
        message = "invalid_picker_entry"
        raise ValueError(message)


@dataclass(frozen=True)
class Application:
    """One locally discovered application."""

    pid: int
    label: str

    def __post_init__(self) -> None:
        """Reject coercion and unbounded display data."""
        _validate(self.pid, self.label, minimum=1, maximum=2147483647)


@dataclass(frozen=True)
class PickerEntry:
    """One local ordinal and display label."""

    index: int
    label: str

    def __post_init__(self) -> None:
        """Reject coercion and unbounded display data."""
        _validate(self.index, self.label, minimum=0, maximum=63)
