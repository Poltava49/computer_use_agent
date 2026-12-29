# Copyright 2026 Computer Use Agent contributors
"""A closed receiver must preserve the CLI output failure contract at exit."""

import subprocess
import sys


def test_real_closed_stdout_retains_exit2_without_traceback() -> None:
    process = subprocess.Popen(
        [sys.executable, "-m", "computer_use_agent.general_acceptance", "plan"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert process.stdout is not None
        process.stdout.close()
        process.stdout = None
        assert process.stdin is not None
        process.stdin.write(b"{}")
        process.stdin.close()
        process.stdin = None
        _, errors = process.communicate(timeout=5)
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
    expected = 2
    assert process.returncode == expected
    assert errors == b""
