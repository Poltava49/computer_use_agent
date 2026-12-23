# Copyright 2026 Computer Use Agent contributors

"""Exact scalar strings and UTF-16 units, independent of platform libraries."""

from collections.abc import Callable
from typing import Never

MAX_DESIRED_SCALARS = 4096
MAX_DESIRED_BYTES = 16384
MAX_READ_UNITS = 131072
MAX_READ_SCALARS = 65536
MAX_READ_BYTES = 262144
_MAX_UNIT = 65535
_HIGH_START = 0xD800
_SURROGATE_END = 0xDFFF
_REASONS = frozenset(
    {
        "invalid_input",
        "invalid_reference",
        "wrong_type",
        "limit",
        "invalid_unicode",
        "unavailable",
        "native_error",
        "closed",
        "busy",
        "cleanup_failed",
    }
)


class CFStringCodecError(Exception):
    """A closed safe reason with no application text, lengths or native IDs."""

    def __init__(self, reason: str) -> None:
        """Accept only known diagnostic codes, never an exception payload."""
        if type(reason) is not str or reason not in _REASONS:
            message = "Invalid codec error"
            raise ValueError(message) from None
        super().__init__("CFString codec error")
        self._reason = reason

    @property
    def reason(self) -> str:
        """Return the finite diagnostic code."""
        return self._reason

    def __repr__(self) -> str:
        """Never include caller values or native exception context."""
        return "CFStringCodecError()"


def fail(reason: str) -> Never:
    """Raise a closed error and suppress raw exception chains."""
    raise CFStringCodecError(reason) from None


def _encode_desired_units(value: str) -> tuple[int, ...]:
    """Preserve exact desired scalars as numeric UTF-16 units, with no BOM."""
    if type(value) is not str:
        fail("invalid_input")
    if len(value) > MAX_DESIRED_SCALARS:
        fail("limit")
    if any(_HIGH_START <= ord(char) <= _SURROGATE_END for char in value):
        fail("invalid_unicode")
    if len(value.encode("utf-8")) > MAX_DESIRED_BYTES:
        fail("limit")
    raw = value.encode("utf-16-le", errors="strict")
    return tuple(raw[index] | raw[index + 1] << 8 for index in range(0, len(raw), 2))


def _decode_units(units: tuple[int, ...]) -> str:
    """Decode the complete sequence strictly; FEFF and noncharacters are data."""
    if type(units) is not tuple:
        fail("invalid_input")
    if len(units) > MAX_READ_UNITS:
        fail("limit")
    if any(type(unit) is not int or not 0 <= unit <= _MAX_UNIT for unit in units):
        fail("invalid_input")
    raw = bytearray()
    for unit in units:
        raw.extend((unit & 0xFF, unit >> 8))
    try:
        value = raw.decode("utf-16-le", errors="strict")
    except UnicodeError:
        fail("invalid_unicode")
    if len(value) > MAX_READ_SCALARS or len(value.encode("utf-8")) > MAX_READ_BYTES:
        fail("limit")
    return value


def closed[T](action: Callable[[], T]) -> T:
    """Close ordinary implementation errors while preserving control-flow interrupts."""
    try:
        return action()
    except CFStringCodecError:
        raise
    except Exception:  # noqa: BLE001
        fail("native_error")


def encode_desired_units(value: str) -> tuple[int, ...]:
    """Encode exact desired scalars; never disclose raw allocation errors."""
    return closed(lambda: _encode_desired_units(value))


def decode_units(units: tuple[int, ...]) -> str:
    """Decode all units strictly with a closed ordinary-error boundary."""
    return closed(lambda: _decode_units(units))
