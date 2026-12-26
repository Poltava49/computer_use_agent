# Copyright 2026 Computer Use Agent contributors
"""Record attempts across the worktrees of one trusted repository."""

import os
import shutil
import sqlite3
import subprocess  # nosec B404
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

_STAGES = ("spec", "plan", "review", "develop", "test", "final")
_OUTCOMES = ("passed", "failed", "cancelled")


def _database() -> Path:
    git = shutil.which("git")
    if not git:
        raise FileNotFoundError
    # Fixed command, no task data or shell expansion.
    directory = subprocess.check_output(  # noqa: S603 # nosec B603
        [git, "rev-parse", "--path-format=absolute", "--git-common-dir"],
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        text=True,
        timeout=10,
    )
    return Path(directory.removesuffix("\n")) / "pipeline.sqlite3"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _validate(number: int, label: str, choices: tuple[str, ...]) -> None:
    if type(number) is not int or number <= 0 or label not in choices:
        message = "Invalid pipeline attempt arguments"
        raise ValueError(message)


def start(issue: int, stage: str) -> int:
    """Open one independently addressable attempt and return its number."""
    _validate(issue, stage, _STAGES)
    with closing(sqlite3.connect(_database())) as db, db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS attempts (
                attempt INTEGER PRIMARY KEY,
                issue INTEGER NOT NULL,
                stage TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                outcome TEXT
            )
        """)
        row = db.execute(
            "INSERT INTO attempts(issue, stage, started_at) VALUES (?, ?, ?)",
            (issue, stage, _now()),
        )
        if row.lastrowid is None:
            message = "Missing attempt number"
            raise RuntimeError(message)
        return row.lastrowid


def finish(attempt: int, outcome: str) -> None:
    """Complete an open attempt exactly once, including across processes."""
    _validate(attempt, outcome, _OUTCOMES)
    with closing(sqlite3.connect(_database())) as db, db:
        # Keep the precondition and write in the same statement.
        updated = db.execute(
            "UPDATE attempts SET finished_at = ?, outcome = ? "
            "WHERE attempt = ? AND finished_at IS NULL",
            (_now(), outcome, attempt),
        )
        if updated.rowcount != 1:
            message = "Unknown or completed attempt"
            raise ValueError(message)
