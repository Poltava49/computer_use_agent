# Copyright 2026 Computer Use Agent contributors
"""Report only bounded, closed test phases after a browser check failure."""

import re
import sys
from pathlib import Path

BYTE_BOUND = 8192
RECORD_BOUND = 128
ARG_COUNT = 2
MAX_STATUS = 255

LABELS = frozenset(
    [
        "provider_mapping",
        "provider_process",
        "provider_success",
        "provider_failure",
        "diagnostic_timeout_stop",
        "cancelled_selection",
    ]
    + [f"diagnostic_{index}" for index in range(6)]
    + [
        f"action_{mode}"
        for mode in (
            "ok",
            "stale",
            "lost",
            "unchanged",
            "no_ack",
            "cancelled",
            "expired",
            "after_send",
        )
    ]
)


def trace_lines(path: Path) -> list[str]:
    """Return closed diagnostics; never return unvalidated input bytes."""
    try:
        with path.open("rb") as stream:
            data = stream.read(BYTE_BOUND + 1)
    except FileNotFoundError:
        return ["trace=missing"]
    except OSError:
        return ["trace=unavailable"]
    return parse_trace(data)


def parse_trace(data: bytes) -> list[str]:
    """Validate the entire bounded trace before publishing any record."""
    if len(data) > BYTE_BOUND:
        return ["trace=oversize"]
    if not data:
        return ["trace=empty"]
    records = data.split(b"\n")
    partial = records.pop()
    if len(records) + bool(partial) > RECORD_BOUND:
        return ["trace=oversize"]
    lines: list[str] = []
    for record in records:
        try:
            label, edge = record.decode("ascii").split(":")
        except (UnicodeDecodeError, ValueError):
            return ["trace=invalid"]
        if label not in LABELS or edge not in {"begin", "end"}:
            return ["trace=invalid"]
        lines.append(f"phase={label}:{edge}")
    if partial:
        lines.append("trace=partial")
    return lines


def main(argv: list[str] | None = None) -> int:
    """Keep reporter completion distinct from the original test exit status."""
    args = sys.argv[1:] if argv is None else argv
    if (
        len(args) != ARG_COUNT
        or re.fullmatch(r"(?:0|[1-9][0-9]{0,2})", args[1]) is None
    ):
        return 2
    status = int(args[1])
    if status > MAX_STATUS:
        return 2
    if status:
        sys.stderr.write(f"BrowserPressChecks failure status={status}\n")
        for line in trace_lines(Path(args[0])):
            sys.stderr.write(line + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
