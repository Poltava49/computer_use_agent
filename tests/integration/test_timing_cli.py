# Copyright 2026 Computer Use Agent contributors

import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

_ROOT = Path(__file__).resolve().parents[2]


def test_shared_attempts(tmp_path: Path) -> None:
    first = tmp_path / "main"
    second = tmp_path / "other"
    first.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PYTHONPATH"] = str(_ROOT)
    # Only fixed Git operations and a disposable local repository.
    for args in (
        ["init", "-q"],
        [
            "-c",
            "user.name=Test",
            "-c",
            "user.email=t@example.org",
            "commit",
            "-qm",
            "root",
            "--allow-empty",
            "--no-gpg-sign",
        ],
        ["worktree", "add", "--detach", str(second), "HEAD"],
    ):
        subprocess.run(["git", *args], cwd=first, env=env, check=True, timeout=15)  # noqa: S603,S607

    def execute(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
        # Fixed Python entry point. Test data never enters a shell.
        return subprocess.run(  # noqa: S603
            [sys.executable, "-m", "agents.pipeline", *args],
            cwd=folder,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )

    def pair(
        *args: str, values: tuple[str, str]
    ) -> list[subprocess.CompletedProcess[str]]:
        ready = Barrier(2, timeout=10)

        def run(folder: Path, value: str) -> subprocess.CompletedProcess[str]:
            ready.wait()
            return execute(folder, *args, value)

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(run, (first, second), values))

    # Inherited hook variables must not redirect metrics.
    env["GIT_DIR"] = str(tmp_path / "missing")
    starts = pair("start", "71", values=("test", "test"))
    for proc in starts:
        proc.check_returncode()
    numbers = {int(p.stdout) for p in starts}
    assert len(numbers) == 2  # noqa: PLR2004
    assert min(numbers) > 0
    outcomes = ("failed", "cancelled")
    results = pair("finish", str(min(numbers)), values=outcomes)
    codes = [p.returncode for p in results]
    assert sorted(codes) == [0, 1]
    assert execute(first, "finish", str(min(numbers)), "passed").returncode
    assert execute(second, "start", "invalid", "test").returncode
    with closing(sqlite3.connect(first / ".git" / "pipeline.sqlite3")) as db:
        assert db.execute(
            "SELECT attempt,outcome FROM attempts ORDER BY attempt"
        ).fetchall() == [
            (min(numbers), outcomes[codes.index(0)]),
            (max(numbers), None),
        ]
