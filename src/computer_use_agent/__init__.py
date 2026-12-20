# Copyright 2026 Computer Use Agent contributors

"""Define task outcomes independently of desktop adapters."""

from enum import StrEnum


class Status(StrEnum):
    """Terminal task states."""

    COMPLETED = "completed"
    UNVERIFIED = "unverified"
    CANCELLED = "cancelled"
    LIMIT_REACHED = "limit_reached"
    FAILED = "failed"


def is_success(status: Status, *, verified: bool) -> bool:
    """Require both completion and independent confirmation."""
    return status is Status.COMPLETED and verified is True
