# Copyright 2026 Computer Use Agent contributors
"""Independent fake-only checks; never starts the real Codex."""

import json
import unittest

from computer_use_agent import codex_events as ct

CANARY = "PRIVATE-CANARY-161"
FINAL = {
    "schema_version": 1,
    "task_id": "00000000-0000-0000-0000-000000000001",
    "snapshot_id": "00000000-0000-0000-0000-000000000002",
    "context_ref": "00000000-0000-0000-0000-000000000003",
    "generation": 1,
    "decision": {"kind": "clarify", "question": "Какой элемент?"},
}


def lines(*events: object) -> bytes:
    return b"".join((json.dumps(x, ensure_ascii=False) + "\n").encode() for x in events)


def finals() -> list[dict[str, object]]:
    return [
        {
            "type": "item.completed",
            "item": {
                "id": "msg1",
                "type": "agent_message",
                "text": json.dumps(FINAL, ensure_ascii=False),
            },
        },
        {"type": "turn.completed", "usage": {"input_tokens": 2, "output_tokens": 2}},
    ]


class DecoderChecks(unittest.TestCase):
    def decode(
        self, blob: bytes, code: int = 0, fragment: int = 0
    ) -> dict[str, object]:
        d = ct.CodexEventDecoder()
        if fragment:
            for i in range(0, len(blob), fragment):
                d.feed(blob[i : i + fragment])
        else:
            d.feed(blob)
        r = d.finish(code)
        assert CANARY not in json.dumps(r, ensure_ascii=False)
        return r

    def reason(self, blob: bytes, reason: str, code: int = 0) -> dict[str, object]:
        r = self.decode(blob, code)
        assert r["status"] == "failed"
        assert r["reason"] == reason
        assert r["response"] is None
        return r

    def test_fragmented_utf8_final(self) -> None:
        for n in (1, 2, 7, 4096):
            with self.subTest(fragment=n):
                r = self.decode(lines(*finals()), fragment=n)
                assert r["status"] == "completed"
                assert r["response"] == FINAL

    def test_metadata(self) -> None:
        for kind in ("reasoning", "todo_list"):
            r = self.decode(
                lines(
                    {
                        "type": "item.completed",
                        "item": {"type": kind, "text": CANARY, "items": []},
                    },
                    *finals(),
                )
            )
            assert r["status"] == "completed"

    def test_provider_error_matrix(self) -> None:
        for event in [
            {"type": "error", "message": CANARY},
            {"type": "turn.failed", "error": {"message": CANARY}},
            {"type": "item.completed", "item": {"type": "error", "message": CANARY}},
        ]:
            with self.subTest(event=event):
                self.reason(lines(event, *finals()), "provider_error")

    def test_forbidden_tools(self) -> None:
        for kind in (
            "command_execution",
            "file_change",
            "mcp_tool_call",
            "collab_tool_call",
            "web_search",
        ):
            with self.subTest(kind=kind):
                self.reason(
                    lines(
                        {
                            "type": "item.started",
                            "item": {"type": kind, "text": CANARY},
                        },
                        *finals(),
                    ),
                    "forbidden_tool",
                )

    def test_unknown_private(self) -> None:
        for event in (
            {"type": CANARY},
            {"type": "item.completed", "item": {"type": CANARY, "text": CANARY}},
        ):
            self.reason(lines(event, *finals()), "protocol_error")

    def test_malformed_shapes(self) -> None:
        for blob in (
            b"[]\n",
            b"null\n",
            b'{"type":5}\n',
            b'{"type":"item.completed","item":[]}\n',
            b"{broken}\n",
            b"\xff\n",
        ):
            with self.subTest(blob=blob):
                self.reason(blob, "protocol_error")

    def test_strict_json(self) -> None:
        for blob in (
            b'{"type":"turn.started","type":"turn.completed"}\n',
            b'{"type":"turn.started","number":NaN}\n',
            b'{"type":"turn.started","number":Infinity}\n',
        ):
            with self.subTest(blob=blob):
                self.reason(blob, "protocol_error")

    def test_missing_multiple_final(self) -> None:
        self.reason(lines({"type": "turn.completed"}), "protocol_error")
        self.reason(lines(*finals(), *finals()), "protocol_error")

    def test_late_final(self) -> None:
        self.reason(lines({"type": "turn.completed"}, *finals()), "protocol_error")

    def test_incomplete_line(self) -> None:
        self.reason(lines(*finals()).rstrip(b"\n"), "protocol_error")

    def test_nonzero_exit(self) -> None:
        self.reason(lines(*finals()), "provider_error", code=9)

    def test_line_events_bounds(self) -> None:
        self.reason(b"X" * 262145, "output_limit")
        self.reason(lines(*[{"type": "turn.started"}] * 4097), "output_limit")
