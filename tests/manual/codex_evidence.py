# Copyright 2026 Computer Use Agent contributors

"""Validate actual CLI MCP evidence without trusting model narrative."""

from enum import StrEnum
from typing import Never

from computer_use_agent.contracts import ActionResult, SetCheckedRequest

_STEPS = 5
_PAIR = 2


class EvidenceCode(StrEnum):
    UNEXPECTED_EVENT = "unexpected_event"
    UNEXPECTED_ITEM = "unexpected_item"
    UNEXPECTED_TOOL = "unexpected_tool"
    UNEXPECTED_SERVER = "unexpected_server"
    TOOL_FAILED = "tool_failed"
    INVALID_OBSERVE = "invalid_observe"
    WRONG_ACTION = "wrong_action"
    WRONG_RESULT = "wrong_result"
    PENDING_CALLS = "pending_calls"
    MISSING_TERMINAL = "missing_terminal"
    PREMATURE_TERMINAL = "premature_terminal"
    LATE_EVENT = "late_event"
    LIFECYCLE_ERROR = "lifecycle_error"
    EXTRA_CALL = "extra_call"


class EvidenceError(ValueError):
    def __init__(
        self, code: EvidenceCode, accepted_steps: int, pending_calls: int
    ) -> None:
        super().__init__("invalid_evidence:" + code.value)
        self.code = code
        self.accepted_steps = accepted_steps
        self.pending_calls = pending_calls


class Evidence:
    def __init__(self) -> None:
        self._step = 0
        self._ids: set[str] = set()
        self._references: set[str] = set()
        self._current: dict[str, object] = {}
        self._pending: dict[str, tuple[object, object]] = {}
        self._terminal = False
        self._types: dict[str, str] = {}
        self._ordinary_done: set[str] = set()

    @property
    def accepted_calls(self) -> int:
        return self._step

    def summary(self) -> dict[str, int | bool]:
        return {
            "accepted_steps": self._step,
            "pending_calls": len(self._pending),
            "terminal": self._terminal,
        }

    def _fail(self, code: EvidenceCode) -> Never:
        raise EvidenceError(code, self._step, len(self._pending)) from None

    def feed(self, event: object) -> None:
        if self._terminal:
            self._fail(EvidenceCode.LATE_EVENT)
        if not isinstance(event, dict):
            self._fail(EvidenceCode.UNEXPECTED_EVENT)
        kind = event.get("type")
        if kind == "turn.completed":
            if self._pending:
                self._fail(EvidenceCode.PENDING_CALLS)
            if self._step != _STEPS:
                self._fail(EvidenceCode.PREMATURE_TERMINAL)
            self._terminal = True
            return
        if kind in {"thread.started", "turn.started"}:
            return
        if kind not in {"item.started", "item.updated", "item.completed"}:
            self._fail(EvidenceCode.UNEXPECTED_EVENT)
        self._item(kind, event.get("item"))

    def _item(self, kind: object, item: object) -> None:
        if not isinstance(item, dict):
            self._fail(EvidenceCode.UNEXPECTED_ITEM)
        if item.get("type") in {"reasoning", "agent_message", "todo_list"}:
            identifier = self._track_type(item)
            if identifier in self._ordinary_done:
                self._fail(EvidenceCode.LIFECYCLE_ERROR)
            if kind == "item.completed":
                self._ordinary_done.add(identifier)
            return
        if item.get("type") != "mcp_tool_call":
            self._fail(EvidenceCode.UNEXPECTED_ITEM)
        if item.get("server") != "cua":
            self._fail(EvidenceCode.UNEXPECTED_SERVER)
        if item.get("tool") not in {"observe", "set_checked"}:
            self._fail(EvidenceCode.UNEXPECTED_TOOL)
        self._track_type(item)
        if item.get("error") is not None:
            self._fail(EvidenceCode.TOOL_FAILED)
        self._lifecycle(kind, item)

    def _track_type(self, item: dict[str, object]) -> str:
        identifier, kind = item.get("id"), item.get("type")
        if not isinstance(identifier, str) or not isinstance(kind, str):
            self._fail(EvidenceCode.LIFECYCLE_ERROR)
        if identifier in self._types and self._types[identifier] != kind:
            self._fail(EvidenceCode.LIFECYCLE_ERROR)
        self._types[identifier] = kind
        return identifier

    def _lifecycle(self, kind: object, item: dict[str, object]) -> None:
        identifier = item.get("id")
        if not isinstance(identifier, str) or identifier in self._ids:
            self._fail(EvidenceCode.LIFECYCLE_ERROR)
        signature = (item.get("tool"), item.get("arguments"))
        if kind == "item.started":
            if identifier in self._pending or item.get("status") != "in_progress":
                self._fail(EvidenceCode.LIFECYCLE_ERROR)
            self._pending[identifier] = signature
        elif kind == "item.updated":
            if (
                self._pending.get(identifier) != signature
                or item.get("status") != "in_progress"
            ):
                self._fail(EvidenceCode.LIFECYCLE_ERROR)
        else:
            if identifier in self._pending and self._pending[identifier] != signature:
                self._fail(EvidenceCode.LIFECYCLE_ERROR)
            self._pending.pop(identifier, None)
            self._completed(item)

    def _completed(self, item: dict[str, object]) -> None:
        identifier = item.get("id")
        if not isinstance(identifier, str) or identifier in self._ids:
            self._fail(EvidenceCode.LIFECYCLE_ERROR)
        self._ids.add(identifier)
        if item.get("status") != "completed" or item.get("error") is not None:
            self._fail(EvidenceCode.TOOL_FAILED)
        result = item.get("result")
        if not isinstance(result, dict):
            self._fail(EvidenceCode.TOOL_FAILED)
        self._call(
            item.get("tool"), item.get("arguments"), result.get("structured_content")
        )
        self._step += 1

    def _call(self, tool: object, arguments: object, result: object) -> None:
        if self._step >= _STEPS:
            self._fail(EvidenceCode.EXTRA_CALL)
        if self._step % 2 == 0:
            if tool != "observe" or arguments != {}:
                self._fail(EvidenceCode.WRONG_ACTION)
            self._observe(result)
            return
        if tool != "set_checked":
            self._fail(EvidenceCode.WRONG_ACTION)
        try:
            request = SetCheckedRequest.from_dict(arguments)
        except ValueError:
            self._fail(EvidenceCode.WRONG_ACTION)
        try:
            actual = ActionResult.from_dict(result)
        except ValueError:
            self._fail(EvidenceCode.WRONG_RESULT)
        expected = "confirmed" if self._step == 1 else "already_set"
        if request.to_dict() != self._current:
            self._fail(EvidenceCode.WRONG_ACTION)
        if actual.reason != expected:
            self._fail(EvidenceCode.WRONG_RESULT)

    def _observe(self, value: object) -> None:
        if not isinstance(value, dict) or set(value) != {
            "snapshot_id",
            "element_id",
            "role",
            "checked",
        }:
            self._fail(EvidenceCode.INVALID_OBSERVE)
        if value["role"] != "checkbox" or value["checked"] is not (self._step != 0):
            self._fail(EvidenceCode.INVALID_OBSERVE)
        request = {key: value[key] for key in ("snapshot_id", "element_id")}
        request["desired"] = True
        try:
            parsed = SetCheckedRequest.from_dict(request)
        except ValueError:
            self._fail(EvidenceCode.INVALID_OBSERVE)
        references = {parsed.snapshot_id, parsed.element_id}
        if len(references) != _PAIR or references & self._references:
            self._fail(EvidenceCode.INVALID_OBSERVE)
        self._references.update(references)
        self._current = parsed.to_dict()

    def finish(self) -> None:
        if self._pending:
            self._fail(EvidenceCode.PENDING_CALLS)
        if not self._terminal:
            self._fail(EvidenceCode.MISSING_TERMINAL)
        if self._step != _STEPS:
            self._fail(EvidenceCode.PREMATURE_TERMINAL)
