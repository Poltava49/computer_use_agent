# Copyright 2026 Computer Use Agent contributors
"""Decode bounded Codex JSONL without retaining private event content."""

import json
import math
from typing import Final

EVENTS: Final = frozenset(
    {
        "thread.started",
        "turn.started",
        "turn.completed",
        "turn.failed",
        "error",
        "item.started",
        "item.updated",
        "item.completed",
    }
)
ITEMS: Final = frozenset(
    {
        "agent_message",
        "reasoning",
        "todo_list",
        "error",
        "command_execution",
        "file_change",
        "mcp_tool_call",
        "collab_tool_call",
        "web_search",
    }
)
TOOLS: Final = ITEMS - {"agent_message", "reasoning", "todo_list", "error"}
MAX_OUTPUT: Final = 1048576
MAX_LINE: Final = 262144
MAX_EVENTS: Final = 4096


def _pairs(items: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in items:
        if key in result:
            message = "Invalid JSON"
            raise ValueError(message)
        result[key] = value
    return result


def _constant(_: str) -> object:
    message = "Invalid JSON"
    raise ValueError(message)


def strict_json(data: bytes | str) -> object:
    """Reject duplicate keys and nonfinite numbers at every nesting level."""
    result = json.loads(data, object_pairs_hook=_pairs, parse_constant=_constant)
    pending: list[object] = [result]
    while pending:
        value = pending.pop()
        if isinstance(value, str):
            value.encode("utf-8")
        elif isinstance(value, float) and not math.isfinite(value):
            message = "Invalid JSON"
            raise ValueError(message)
        elif isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return result


class CodexEventDecoder:
    """Publish one final object only after a completed, error-free turn."""

    def __init__(self) -> None:
        """Initialize an empty bounded stream."""
        self._buffer = bytearray()
        self._bytes = 0
        self._events = 0
        self._reason: str | None = None
        self._response: dict[str, object] | None = None
        self._completed = False
        self._finished = False
        self._first_event: str | None = None
        self._first_item: str | None = None
        self._counters = {"event." + key: 0 for key in EVENTS | {"unknown"}}
        self._counters.update({"item." + key: 0 for key in ITEMS | {"unknown"}})

    @property
    def failed(self) -> bool:
        """Expose failure without exposing the discarded event."""
        return self._reason is not None

    def abort(self, reason: str) -> None:
        """Preserve the first fixed transport failure."""
        allowed = {
            "provider_error",
            "protocol_error",
            "forbidden_tool",
            "deadline",
            "cancelled",
            "output_limit",
            "spawn_failed",
            "cleanup_failed",
            "io_failed",
            "invalid_input",
        }
        if reason not in allowed:
            message = "Invalid reason"
            raise ValueError(message)
        if self._reason is None:
            self._reason = reason
            self._response = None
        self._buffer.clear()

    def _count(self, prefix: str, kind: str) -> None:
        key = prefix + "." + kind
        self._counters[key] = min(65535, self._counters[key] + 1)

    def _reject(self, reason: str, event: str, item: str | None = None) -> None:
        if self._reason is None:
            self._first_event = event if event in EVENTS else "unknown"
            self._first_item = item if item in ITEMS else ("unknown" if item else None)
        self.abort(reason)

    def feed(self, chunk: bytes) -> None:
        """Consume fragmented bytes with bounded buffering and event count."""
        if self._finished:
            self.abort("protocol_error")
            return
        self._bytes += len(chunk)
        if self._bytes > MAX_OUTPUT:
            self.abort("output_limit")
        if self.failed:
            return
        self._buffer.extend(chunk)
        while b"\n" in self._buffer and not self.failed:
            end = self._buffer.index(10)
            if end > MAX_LINE:
                self.abort("output_limit")
                break
            line = bytes(self._buffer[:end])
            del self._buffer[: end + 1]
            self._events += 1
            if self._events > MAX_EVENTS:
                self.abort("output_limit")
                break
            self._consume(line)
        if len(self._buffer) > MAX_LINE:
            self.abort("output_limit")

    def _consume(self, line: bytes) -> None:
        try:
            event = strict_json(line)
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                self._reject("protocol_error", "unknown")
                return
            kind = event["type"]
            canonical = kind if kind in EVENTS else "unknown"
            self._count("event", canonical)
            if canonical == "unknown":
                self._reject("protocol_error", canonical)
            elif kind in {"error", "turn.failed"}:
                self._reject("provider_error", kind)
            elif kind.startswith("item."):
                self._item(kind, event.get("item"))
            elif kind == "turn.completed":
                if self._completed or self._response is None:
                    self._reject("protocol_error", kind)
                self._completed = True
        except (ValueError, UnicodeError, RecursionError):
            self._reject("protocol_error", "unknown")

    def _item(self, event: str, item: object) -> None:
        if not isinstance(item, dict) or not isinstance(item.get("type"), str):
            self._reject("protocol_error", event, "unknown")
            return
        kind = item["type"]
        canonical = kind if kind in ITEMS else "unknown"
        self._count("item", canonical)
        if canonical == "unknown":
            self._reject("protocol_error", event, canonical)
        elif kind == "error":
            self._reject("provider_error", event, kind)
        elif kind in TOOLS:
            self._reject("forbidden_tool", event, kind)
        elif self._completed:
            self._reject("protocol_error", event, kind)
        elif kind == "agent_message" and event == "item.completed":
            text = item.get("text")
            if not isinstance(text, str) or self._response is not None:
                self._reject("protocol_error", event, kind)
                return
            response = strict_json(text)
            if not isinstance(response, dict):
                self._reject("protocol_error", event, kind)
                return
            self._response = response

    def finish(self, exit_code: int) -> dict[str, object]:
        """Return only fixed diagnostics and the validated JSON object."""
        if self._buffer or not self._completed or self._response is None:
            self.abort("protocol_error")
        if exit_code != 0:
            self.abort("provider_error")
        self._finished = True
        reason = self._reason or "complete"
        return {
            "schema_version": 1,
            "status": (
                "cancelled"
                if reason == "cancelled"
                else "failed"
                if self._reason
                else "completed"
            ),
            "reason": reason,
            "response": self._response if self._reason is None else None,
            "diagnostics": {
                "counters": dict(self._counters),
                "first_rejected_event": self._first_event,
                "first_rejected_item": self._first_item,
                "cleanup_failed": False,
            },
        }
