# Copyright 2026 Computer Use Agent contributors
"""Standard closed TextIO ValueError must follow the accepted output policy."""

import importlib
import io
from unittest.mock import patch

import pytest


@pytest.mark.parametrize("phase", ["write", "flush"])
def test_closed_textio_value_error_is_exit2_without_retry(phase: str) -> None:
    module = importlib.import_module("computer_use_agent.general_acceptance")

    class Input:
        buffer = io.BytesIO(b"{}")

    class Output:
        writes = 0
        flushes = 0

        def write(self, text: str) -> int:
            self.writes += 1
            if phase == "write":
                message = "I/O operation on closed file"
                raise ValueError(message)
            return len(text)

        def flush(self) -> None:
            self.flushes += 1
            if phase == "flush":
                message = "I/O operation on closed file"
                raise ValueError(message)

    output = Output()
    with (
        patch.object(module.sys, "stdin", Input()),
        patch.object(module.sys, "stdout", output),
    ):
        code = module.main(["plan"])
    expected = 2
    assert code == expected
    assert output.writes == 1
    assert output.flushes <= 1
