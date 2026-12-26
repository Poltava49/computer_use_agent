# Copyright 2026 Computer Use Agent contributors
"""Check one trusted commit outside the developer's worktree."""

import os
import re
import shutil
import signal
import subprocess  # nosec B404
import sys
import tempfile
from contextlib import suppress
from pathlib import Path


def make_environment() -> dict[str, str]:
    """Prevent inherited Make flags from skipping checks or ignoring failures."""
    blocked = {
        "MAKEFLAGS",
        "MAKEFILES",
        "MFLAGS",
        "MAKEOVERRIDES",
        "GNUMAKEFLAGS",
    }
    return {key: value for key, value in os.environ.items() if key not in blocked}


def _environment() -> dict[str, str]:
    # Git hooks and uv run may export paths into the caller's checkout.
    env = {
        key: value
        for key, value in make_environment().items()
        if not key.startswith(("GIT_", "UV_PROJECT"))
        and key
        not in {
            "PYTHONPATH",
            "PYTHONHOME",
            "UV_WORKING_DIR",
        }
    }
    active = env.pop("VIRTUAL_ENV", "")
    excluded = {str(Path(active) / "bin"), str(Path.cwd() / ".venv/bin")}
    env["PATH"] = os.pathsep.join(
        item for item in os.get_exec_path() if item not in excluded
    )
    env["GIT_NO_REPLACE_OBJECTS"] = "1"
    return env


def _executable(name: str, env: dict[str, str]) -> str:
    executable = shutil.which(name, path=env["PATH"])
    if not executable:
        raise FileNotFoundError(name)
    return executable


def _git(directory: Path, *args: str) -> str:
    env = _environment()
    # Fixed Git operations with a validated SHA and a private path.
    result = subprocess.run(  # noqa: S603  # nosec B603
        [_executable("git", env), *args],
        cwd=directory,
        env=env,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    )
    return result.stdout.strip()


def _verify(tree: Path, sha: str) -> None:
    if _git(tree, "rev-parse", "HEAD") != sha or _git(
        tree,
        "status",
        "--porcelain",
        "--untracked-files=no",
        "--ignore-submodules=none",
    ):
        message = "Worktree does not match the requested commit"
        raise RuntimeError(message)


def _run(tree: Path) -> None:
    env = _environment()
    env["UV_PROJECT_ENVIRONMENT"] = str(tree / ".venv")
    # The caller selects a trusted commit for this fixed target.
    command = [_executable("make", env), "check"]
    with subprocess.Popen(  # noqa: S603  # nosec B603
        command, cwd=tree, env=env, start_new_session=True
    ) as process:
        try:
            code = process.wait()
        except KeyboardInterrupt:
            # Give Make time to reap its jobs before removing the checkout.
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGINT)
            try:
                process.wait(timeout=15)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            raise
        if code:
            raise subprocess.CalledProcessError(code, command)


def check(sha: str) -> None:
    """Run make check at a trusted commit and release only our checkout."""
    root = Path.cwd()
    if (
        not re.fullmatch("[0-9a-f]{40}", sha)
        or _git(root, "cat-file", "-t", sha) != "commit"
    ):
        message = "Expected a full local commit SHA"
        raise ValueError(message)
    sys.stdout.write(f"Checking {sha}\n")
    sys.stdout.flush()
    with tempfile.TemporaryDirectory() as parent:
        tree = Path(parent).resolve() / "checkout"
        try:
            _git(root, "worktree", "add", "--detach", str(tree), sha)
            _verify(tree, sha)
            try:
                _run(tree)
            finally:
                _verify(tree, sha)
        finally:
            if tree.exists():
                try:
                    _git(root, "worktree", "remove", "--force", str(tree))
                except (OSError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
                    sys.stderr.write("Worktree cleanup failed\n")
                    if exc.__context__ is not None:
                        sys.stderr.write("Check also failed or was interrupted\n")
                    raise
