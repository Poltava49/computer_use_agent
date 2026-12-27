# Copyright 2026 Computer Use Agent contributors
"""Reject non-scalar strings and overflowing numbers before private IPC."""

import json

import pytest

from computer_use_agent.codex_events import CodexEventDecoder


@pytest.mark.parametrize("value", ['"\\ud800"', "1e999"])
def test_final_values_are_valid_scalar_json(value: str) -> None:
    decoder = CodexEventDecoder()
    final = '{"value":' + value + "}"
    event = {"type": "item.completed", "item": {"type": "agent_message", "text": final}}
    decoder.feed((json.dumps(event) + '\n{"type":"turn.completed"}\n').encode())
    reply = decoder.finish(0)
    assert reply["status"] == "failed"
    assert reply["reason"] == "protocol_error"
    assert reply["response"] is None
