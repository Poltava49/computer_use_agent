# Copyright 2026 Computer Use Agent contributors

"""Validate actual CLI MCP evidence without trusting model narrative."""

from typing import Never

from computer_use_agent.contracts import ActionResult, SetCheckedRequest

_STEPS = 5
_PAIR = 2


def fail() -> Never:
    message = "invalid_evidence"
    raise ValueError(message)


class Evidence:
    def __init__(self) -> None:
        self._step = 0
        self._ids: set[str] = set()
        self._references: set[str] = set()
        self._current: dict[str, object] = {}
        self._pending: dict[str, tuple[object, object]] = {}
        self._terminal = False

    def feed(self, event: object) -> None:
        if self._terminal or not isinstance(event, dict):
            fail()
        kind = event.get("type")
        if kind == "turn.completed":
            if self._step != _STEPS or self._pending:
                fail()
            self._terminal = True
            return
        if kind in {"thread.started", "turn.started"}:
            return
        if kind not in {"item.started", "item.updated", "item.completed"}:
            fail()
        item = event.get("item")
        if not isinstance(item, dict):
            fail()
        if item.get("type") in {"reasoning", "agent_message", "todo_list"}:
            return
        if item.get("type") != "mcp_tool_call" or item.get("server") != "cua":
            fail()
        if item.get("tool") not in {"observe", "set_checked"}:
            fail()
        self._lifecycle(kind, item)

    def _lifecycle(self, kind: object, item: dict[str, object]) -> None:
        identifier = item.get("id")
        if not isinstance(identifier, str) or identifier in self._ids:
            fail()
        signature = (item.get("tool"), item.get("arguments"))
        if kind == "item.started":
            if identifier in self._pending or item.get("status") != "in_progress":
                fail()
            self._pending[identifier] = signature
        elif kind == "item.updated":
            if (
                self._pending.get(identifier) != signature
                or item.get("status") != "in_progress"
            ):
                fail()
        else:
            if identifier in self._pending and self._pending[identifier] != signature:
                fail()
            self._pending.pop(identifier, None)
            self._completed(item)

    def _completed(self, item: dict[str, object]) -> None:
        identifier = item.get("id")
        if not isinstance(identifier, str) or identifier in self._ids:
            fail()
        self._ids.add(identifier)
        if item.get("status") != "completed" or item.get("error") is not None:
            fail()
        result = item.get("result")
        if not isinstance(result, dict):
            fail()
        self._call(
            item.get("tool"), item.get("arguments"), result.get("structured_content")
        )
        self._step += 1

    def _call(self, tool: object, arguments: object, result: object) -> None:
        if self._step >= _STEPS:
            fail()
        if self._step % 2 == 0:
            if tool != "observe" or arguments != {}:
                fail()
            self._observe(result)
            return
        if tool != "set_checked":
            fail()
        try:
            request = SetCheckedRequest.from_dict(arguments)
            actual = ActionResult.from_dict(result)
        except ValueError:
            fail()
        expected = "confirmed" if self._step == 1 else "already_set"
        if request.to_dict() != self._current or actual.reason != expected:
            fail()

    def _observe(self, value: object) -> None:
        if not isinstance(value, dict) or set(value) != {
            "snapshot_id",
            "element_id",
            "role",
            "checked",
        }:
            fail()
        if value["role"] != "checkbox" or value["checked"] is not (self._step != 0):
            fail()
        request = {key: value[key] for key in ("snapshot_id", "element_id")}
        request["desired"] = True
        try:
            parsed = SetCheckedRequest.from_dict(request)
        except ValueError:
            fail()
        references = {parsed.snapshot_id, parsed.element_id}
        if len(references) != _PAIR or references & self._references:
            fail()
        self._references.update(references)
        self._current = parsed.to_dict()

    def finish(self) -> None:
        if self._step != _STEPS or self._pending or not self._terminal:
            fail()
