# Copyright 2026 Computer Use Agent contributors
"""Bounded native test execution with closed timeout progress diagnostics."""

import os
import re
import signal
import subprocess
import sys

_MAX_CAPTURE_BYTES = 65536
_MAX_MARKERS = 32
_MAX_ELAPSED_MS = 60000

_MARKER = re.compile(
    rb"whisper_check case="
    rb"(?:exit|valid|limit256|limit257|overflow|invalid|control|empty|cancel|restart|suite)"
    rb" stage=(?:begin|complete|helper_ready|stop_requested|cleanup_complete|accepted)"
    rb" elapsed_ms=(0|[1-9][0-9]{0,4})"
)


def closed_markers(data: bytes) -> list[str]:
    """Return only complete, bounded diagnostic lines from captured bytes."""
    result: list[str] = []
    for line in data[:_MAX_CAPTURE_BYTES].split(b"\n")[:-1]:
        match = _MARKER.fullmatch(line)
        if match is not None and int(match.group(1)) <= _MAX_ELAPSED_MS:
            result.append(line.decode("ascii"))
    return result[-_MAX_MARKERS:]


def run_step(argv: list[str], budget: int, phase: str) -> int:
    """Run one source-controlled check with its original timeout and exit code."""
    # Commands come from the fixed native test orchestration, never user input.
    child = subprocess.Popen(  # noqa: S603
        argv, start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        out, err = child.communicate(timeout=budget)
    except subprocess.TimeoutExpired:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
        out, err = child.communicate(timeout=5)
        for line in (closed_markers(out) + closed_markers(err))[-_MAX_MARKERS:]:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        name = "compile" if phase == "compile" else "runtime"
        sys.stdout.write(f"phase={name} status=TIMEOUT\n")
        sys.stdout.flush()
        return 124
    for value in (out, err):
        if value:
            sys.stdout.write(value[:_MAX_CAPTURE_BYTES].decode("utf-8", "replace"))
    assert child.returncode is not None
    return child.returncode
