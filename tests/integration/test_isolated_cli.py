# Copyright 2026 Computer Use Agent contributors
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from agents import pipeline

if TYPE_CHECKING:
    from collections.abc import Callable


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[..., str]:
    git = shutil.which("git")
    assert git
    root = tmp_path / "source"
    root.mkdir()
    monkeypatch.chdir(root)

    def invoke(*args: str) -> str:
        return subprocess.check_output(  # noqa: S603 - test repo
            [git, *args], text=True
        ).strip()

    invoke("init", "-q")
    invoke("config", "user.email", "test@example.invalid")
    invoke("config", "user.name", "Test")
    return invoke


@pytest.mark.parametrize(
    "last",
    [
        "true",
        "false",
        "touch extra && git add extra",
        "echo dirty > file",
        "git checkout -q --detach newer",
    ],
)
def test_check_commit(
    repo: Callable[..., str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    last: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    marker = tmp_path / "count"
    monkeypatch.setenv("COUNT", str(marker))
    Path("Makefile").write_text(
        "check:\n"
        '\techo ran >> "$$COUNT"\n'
        '\ttest "$$(cat file)" = first\n'
        '\ttest "$$UV_PROJECT_ENVIRONMENT" = "$$PWD/.venv"\n'
        '\ttest -z "$$VIRTUAL_ENV"\n'
        "\t! git symbolic-ref -q HEAD\n"
        f"\t{last}\n"
    )
    source = Path("file")
    source.write_text("first")
    repo("add", ".")
    repo("commit", "-qm", "first")
    sha = repo("rev-parse", "HEAD")
    source.write_text("second")
    repo("commit", "-qam", "second")
    repo("branch", "newer")
    repo("worktree", "add", "--detach", str(tmp_path / "other"), "HEAD")
    source.write_text("local")
    before = repo("worktree", "list", "--porcelain")
    with monkeypatch.context() as env:
        for key in [
            "UV_PROJECT_ENVIRONMENT",
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
        ]:
            env.setenv(key, str(tmp_path / "foreign"))
        env.setattr(sys, "argv", ["agents.pipeline", "check", sha])
        result = pipeline.main()
    assert sha in capsys.readouterr().out
    assert (result == 0) == (last == "true")
    assert marker.read_text() == "ran\n"
    assert source.read_text() == "local"
    assert repo("worktree", "list", "--porcelain") == before
    assert not (tmp_path / "foreign").exists()


def test_not_commit(repo: Callable[..., str], monkeypatch: pytest.MonkeyPatch) -> None:
    Path("blob").write_text("content")
    blob = repo("hash-object", "-w", "blob")
    for sha in ["0" * 40, blob]:
        monkeypatch.setattr(sys, "argv", ["agents.pipeline", "check", sha])
        assert pipeline.main() != 0
