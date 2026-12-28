# Copyright 2026 Computer Use Agent contributors
"""Bounded, payload-free signal evidence for the synthetic cleanup check."""

import errno
import os
import signal
from collections.abc import Callable

_LIMIT = 2


class CleanupSignalTrace:
    """Delegate the original signals and retain only closed diagnostic fields."""

    def __init__(self, delegate: Callable[[int, int], None] = os.killpg) -> None:
        """Keep the delegate without recording process identity."""
        self._delegate = delegate
        self._records: list[dict[str, str | int | None]] = []

    @property
    def records(self) -> list[dict[str, str | int | None]]:
        """Return isolated copies of the at most two diagnostic records."""
        return [dict(record) for record in self._records]

    def _record(self, name: str, result: str, code: int | None) -> None:
        if len(self._records) < _LIMIT:
            self._records.append({"signal": name, "result": result, "errno": code})

    def __call__(self, pid: int, sig: int) -> None:
        """Forward one TERM/KILL call and re-raise the original failure."""
        names: dict[int, str] = {signal.SIGTERM: "term", signal.SIGKILL: "kill"}
        name = names[sig]
        try:
            self._delegate(pid, sig)
        except OSError as error:
            code = error.errno if type(error.errno) is int else None
            if code == errno.ESRCH:
                result = "esrch"
            elif code in (errno.EPERM, errno.EACCES):
                result = "permission"
            else:
                result = "other"
            self._record(name, result, code)
            raise
        else:
            self._record(name, "ok", None)
