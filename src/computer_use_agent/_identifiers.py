# Copyright 2026 Computer Use Agent contributors

"""Validate public references independently of the underlying action."""

from typing import TypeGuard
from uuid import RFC_4122, UUID

_UUID_VERSION = 4


def is_canonical_uuid4(value: object) -> TypeGuard[str]:
    """Accept only exact strings in the canonical RFC 4122 UUIDv4 form."""
    if type(value) is not str:
        return False
    try:
        parsed = UUID(value)
    except ValueError:
        return False
    return (
        parsed.version == _UUID_VERSION
        and parsed.variant == RFC_4122
        and str(parsed) == value
    )
