# Copyright 2026 Computer Use Agent contributors

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agents import evaluate

_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("makeflags", [None, "-n", "-i"])
def test_review_checks_docs_before_state(tmp_path: Path, makeflags: str | None) -> None:
    for folder in ("specs", ".github", "agents"):
        (tmp_path / folder).mkdir()
    for filename in ("AGENTS.md", "README.md"):
        (tmp_path / filename).write_text("# Title\n")
    # Use the installed rumdl directly in this minimal repository.
    makefile = (_ROOT / "Makefile").read_text()
    (tmp_path / "Makefile").write_text(makefile + "\noverride UV :=\n")
    state = tmp_path / "state.json"
    document = tmp_path / "specs" / "example.md"

    def run() -> subprocess.CompletedProcess[str]:
        env = dict(os.environ, PYTHONPATH=str(_ROOT))
        if makeflags:
            env["MAKEFLAGS"] = makeflags
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
        # Fixed Python module with a temporary state file.
        return subprocess.run(  # noqa: S603
            [sys.executable, "-m", "agents.pipeline", "review", str(state)],
            capture_output=True,
            text=True,
            timeout=30,
            cwd=tmp_path,
            env=env,
            check=False,
        )

    document.write_text("# Title\n\n" + "long " * 25 + "line\n")
    if makeflags:
        state.write_bytes((_ROOT / "agents/example.json").read_bytes())
    blocked = run()
    assert blocked.returncode != 0
    assert "MD013" in blocked.stderr
    assert not blocked.stdout
    if makeflags:
        state.unlink()
    document.write_text("# Title\n")
    for contents in (None, '{"spec":1,"spec":2}'):
        if contents:
            state.write_text(contents)
        invalid = run()
        assert invalid.returncode != 0
        assert not json.loads(invalid.stdout)["ok"]
    state.write_bytes((_ROOT / "agents/example.json").read_bytes())
    valid = run()
    assert valid.returncode == 0, valid.stderr
    assert json.loads(valid.stdout) == evaluate(
        "reviewer", json.loads(state.read_text())
    )
