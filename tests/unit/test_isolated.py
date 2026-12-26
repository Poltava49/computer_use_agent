# Copyright 2026 Computer Use Agent contributors
from pathlib import Path
from unittest.mock import patch

import pytest

from agents import isolated

_SHA = "a" * 40


@pytest.mark.parametrize("sha", ["HEAD", "abcd", _SHA.upper(), _SHA + "\n"])
def test_invalid_commit(sha: str) -> None:
    with patch.object(isolated, "_git") as git, pytest.raises(ValueError, match="SHA"):
        isolated.check(sha)
    git.assert_not_called()


@pytest.mark.parametrize("failure", [KeyboardInterrupt, RuntimeError])
def test_failure_plus_cleanup(
    failure: type[BaseException], capsys: pytest.CaptureFixture[str]
) -> None:
    def git(directory: Path, *args: str) -> str:
        if args[:2] == ("worktree", "add"):
            Path(args[-2]).mkdir()
        if args[:2] == ("worktree", "remove"):
            raise PermissionError
        return "commit"

    with (
        patch.object(isolated, "_git", git),
        patch.object(isolated, "_verify"),
        patch.object(isolated, "_run", side_effect=failure),
        pytest.raises(PermissionError) as exc,
    ):
        isolated.check(_SHA)
    assert isinstance(exc.value.__context__, failure)
    assert "cleanup failed" in capsys.readouterr().err


@pytest.mark.parametrize("status", [["other"], [_SHA, " M file"], [_SHA, "M  file"]])
def test_precondition_blocks_make(status: list[str]) -> None:
    with (
        patch.object(isolated, "_git", side_effect=["commit", "", *status]),
        patch.object(isolated, "_run") as run,
        pytest.raises(RuntimeError),
    ):
        isolated.check(_SHA)
    run.assert_not_called()
