# Copyright 2026 Computer Use Agent contributors
import signal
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


def test_interrupt_drains_make_before_removing_worktree() -> None:
    events: list[str] = []

    def git(directory: Path, *args: str) -> str:
        if args[:2] == ("worktree", "add"):
            Path(args[-2]).mkdir()
        if args[:2] == ("worktree", "remove"):
            events.append("remove")
        return "commit"

    def wait(*args: object, **kwargs: object) -> int:
        if not events:
            events.append("interrupt")
            raise KeyboardInterrupt
        events.append("exit")
        return -signal.SIGINT

    with (
        patch.object(isolated, "_git", git),
        patch.object(isolated, "_verify"),
        patch.object(isolated.subprocess, "Popen") as launch,
        patch.object(isolated.os, "killpg") as notify,
    ):
        process = launch.return_value
        process.__enter__.return_value = process
        process.pid = 1234
        process.wait.side_effect = wait
        process.communicate.side_effect = KeyboardInterrupt
        notify.side_effect = lambda *_: events.append("signal")
        with pytest.raises(KeyboardInterrupt):
            isolated.check(_SHA)

    new_session = launch.call_args.kwargs.get("start_new_session")
    assert new_session
    notify.assert_called_once_with(process.pid, signal.SIGINT)
    assert events == ["interrupt", "signal", "exit", "remove"]
