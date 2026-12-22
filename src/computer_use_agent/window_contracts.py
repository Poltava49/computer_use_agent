# Copyright 2026 Computer Use Agent contributors
"""Strict structural contracts, with no application text or values."""

import json
from dataclasses import dataclass
from typing import Never
from uuid import RFC_4122, UUID, uuid4

_ROLES = {"window", "group", "button", "text_field", "checkbox", "other"}
_REASONS = {
    "denied",
    "target_changed",
    "unsupported",
    "budget",
    "timeout",
    "busy",
    "closed",
    "internal_error",
}
_MAX_NODES = 64
_MAX_CHILDREN = 16
_MAX_DEPTH = 4
_MAX_BYTES = 32768
TTL_MS = 10000
_UUID_VERSION = 4


def _invalid() -> Never:
    message = "Invalid window contract"
    raise ValueError(message)


class WindowReadError(Exception):
    """One safe closed reason; private native details are never attached."""

    def __init__(self, reason: str) -> None:
        """Accept only a public finite error code."""
        if type(reason) is not str or reason not in _REASONS:
            _invalid()
        super().__init__(reason)
        self._reason = reason

    @property
    def reason(self) -> str:
        """Return the validated finite public code."""
        return self._reason


@dataclass(frozen=True)
class NativeNode:
    """One bounded structural node, without an AX reference."""

    role: str
    parent: int | None
    index: int
    enabled: bool | None

    def __post_init__(self) -> None:
        """Reject coercion and values outside the native boundary."""
        if type(self.role) is not str or self.role not in _ROLES:
            _invalid()
        if self.parent is not None and (
            type(self.parent) is not int or self.parent < 0
        ):
            _invalid()
        if type(self.index) is not int or not 0 <= self.index < _MAX_CHILDREN:
            _invalid()
        if self.enabled is not None and type(self.enabled) is not bool:
            _invalid()


@dataclass(frozen=True)
class NativeTree:
    """A bounded tree in parent-before-child order."""

    nodes: tuple[NativeNode, ...]
    truncated: bool

    def __post_init__(self) -> None:
        """Check root, depth and sibling uniqueness before publication."""
        if type(self.nodes) is not tuple or not 0 < len(self.nodes) <= _MAX_NODES:
            _invalid()
        if type(self.truncated) is not bool:
            _invalid()
        depths: list[int] = []
        siblings: set[tuple[int, int]] = set()
        for position, node in enumerate(self.nodes):
            if type(node) is not NativeNode:
                _invalid()
            if position == 0:
                if node.role != "window" or node.parent is not None or node.index != 0:
                    _invalid()
                depths.append(0)
                continue
            if node.parent is None or node.parent >= position or node.role == "window":
                _invalid()
            parent = self.nodes[node.parent]
            depth = depths[node.parent] + 1
            key = (node.parent, node.index)
            if depth > _MAX_DEPTH or key in siblings or parent.role == "text_field":
                _invalid()
            siblings.add(key)
            depths.append(depth)


@dataclass(frozen=True)
class WindowSnapshot:
    """Immutable public snapshot with independent random identifiers."""

    tree: NativeTree
    snapshot_id: str
    element_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        """Reject malformed or reused public references in direct construction."""
        if type(self.tree) is not NativeTree or type(self.element_ids) is not tuple:
            _invalid()
        if len(self.element_ids) != len(self.tree.nodes):
            _invalid()
        identifiers = (self.snapshot_id, *self.element_ids)
        for value in identifiers:
            if type(value) is not str:
                _invalid()
            try:
                parsed = UUID(value)
            except ValueError:
                _invalid()
            if (
                parsed.version != _UUID_VERSION
                or parsed.variant != RFC_4122
                or str(parsed) != value
            ):
                _invalid()
        if len(set(identifiers)) != len(identifiers):
            _invalid()

    @classmethod
    def from_tree(cls, tree: NativeTree) -> "WindowSnapshot":
        """Generate all public references independently of native identities."""
        if type(tree) is not NativeTree:
            _invalid()
        return cls(tree, str(uuid4()), tuple(str(uuid4()) for _ in tree.nodes))

    def to_dict(self) -> dict[str, object]:
        """Return a fresh closed object within the UTF-8 response budget."""
        nodes = [
            {
                "element_id": self.element_ids[position],
                "role": node.role,
                "parent_id": self.element_ids[node.parent]
                if node.parent is not None
                else None,
                "index": node.index,
                "enabled": node.enabled,
            }
            for position, node in enumerate(self.tree.nodes)
        ]
        value: dict[str, object] = {
            "snapshot_id": self.snapshot_id,
            "ttl_ms": TTL_MS,
            "nodes": nodes,
            "truncated": self.tree.truncated,
        }
        if len(json.dumps(value).encode()) > _MAX_BYTES:
            reason = "budget"
            raise WindowReadError(reason)
        return value
