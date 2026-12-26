# Copyright 2026 Computer Use Agent contributors

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from agents import timing


@pytest.mark.parametrize(
    "stage", ["spec", "plan", "review", "develop", "test", "final"]
)
def test_attempt_clock_and_retries(stage: str, tmp_path: Path) -> None:
    db = tmp_path / "clock.db"
    before = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
    after = datetime(2027, 1, 1, tzinfo=UTC)
    with (
        patch.object(timing, "_database", return_value=db),
        patch.object(timing, "datetime") as clock,
    ):
        clock.now.return_value = before
        ids = [timing.start(1, stage) for _ in range(4)]
        clock.now.return_value = after
        for number, result in zip(
            ids[:3], ("passed", "cancelled", "failed"), strict=True
        ):
            timing.finish(number, result)
        clock.now.assert_called_with(UTC)
        with pytest.raises(ValueError, match="Unknown"):
            timing.finish(ids[-1] + 1, "failed")
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute(
            "SELECT issue,stage,started_at,finished_at,outcome "
            "FROM attempts ORDER BY attempt"
        ).fetchall() == [
            (1, stage, before.isoformat(), after.isoformat(), "passed"),
            (1, stage, before.isoformat(), after.isoformat(), "cancelled"),
            (1, stage, before.isoformat(), after.isoformat(), "failed"),
            (1, stage, before.isoformat(), None, None),
        ]


@pytest.mark.parametrize("number", [0, -1, True])
def test_invalid_numbers(number: int) -> None:
    with pytest.raises(ValueError, match="Invalid"):
        timing.start(number, "spec")
    with pytest.raises(ValueError, match="Invalid"):
        timing.finish(number, "passed")


def test_unknown_labels() -> None:
    with pytest.raises(ValueError, match="Invalid"):
        timing.start(1, "secret")
    with pytest.raises(ValueError, match="Invalid"):
        timing.finish(1, "secret")


def test_unwritable_database(tmp_path: Path) -> None:
    with (
        patch.object(timing, "_database", return_value=tmp_path),
        pytest.raises(sqlite3.OperationalError),
    ):
        timing.start(1, "test")
