# Copyright 2026 Computer Use Agent contributors
"""Run development checks and record stage attempts from the repository root."""

import shutil
import sqlite3

# Only the fixed documentation check runs in the trusted checkout.
import subprocess  # nosec B404
import sys

from agents import isolated, timing
from agents.__main__ import main as validate_role


def review(filename: str) -> int:
    """Check repository Markdown before emitting the contract version."""
    make = shutil.which("make")
    if not make:
        raise FileNotFoundError
    # Keep stdout reserved for the existing reviewer JSON verdict.
    subprocess.run(  # noqa: S603  # nosec B603
        [make, "lint-docs"],
        check=True,
        stdout=sys.stderr,
        timeout=120,
        env=isolated.make_environment(),
    )
    return validate_role(["reviewer", filename])


def main() -> int:
    """Execute one command, keeping task contents out of error messages."""
    try:
        match sys.argv[1:]:
            case ["review", filename]:
                return review(filename)
            case ["check", sha]:
                isolated.check(sha)
            case ["start", issue, stage]:
                attempt = timing.start(int(issue), stage)
                sys.stdout.write(f"{attempt}\n")
            case ["finish", attempt_id, outcome]:
                timing.finish(int(attempt_id), outcome)
            case _:
                sys.stderr.write(
                    "Usage: review STATE | check SHA | start ISSUE STAGE | "
                    "finish ATTEMPT OUTCOME\n"
                )
                return 2
    except KeyboardInterrupt:
        sys.stderr.write("Pipeline interrupted\n")
        return 130
    except (
        OSError,
        ValueError,
        RuntimeError,
        sqlite3.Error,
        OverflowError,
        subprocess.SubprocessError,
    ) as exc:
        sys.stderr.write(f"Pipeline failed: {type(exc).__name__}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
