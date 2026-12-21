# Copyright 2026 Computer Use Agent contributors
from uuid import uuid4

import pytest

from computer_use_agent.window_contracts import NativeNode, NativeTree, WindowSnapshot


@pytest.mark.parametrize(
    "nodes",
    [
        (),
        (NativeNode("button", None, 0, None),),
        (
            NativeNode("window", None, 0, None),
            NativeNode("text_field", 0, 0, None),
            NativeNode("button", 1, 0, None),
        ),
        tuple([NativeNode("window", None, 0, None)] * 65),
    ],
)
def test_invalid_structure(nodes: tuple[NativeNode, ...]) -> None:
    with pytest.raises(ValueError, match="Invalid window contract"):
        NativeTree(nodes, truncated=False)


def test_snapshot_closed_and_unique() -> None:
    tree = NativeTree(
        (
            NativeNode("window", None, 0, None),
            NativeNode("checkbox", 0, 0, enabled=True),
        ),
        truncated=False,
    )
    first, second = WindowSnapshot.from_tree(tree), WindowSnapshot.from_tree(tree)
    value = first.to_dict()
    assert set(value) == {"snapshot_id", "ttl_ms", "nodes", "truncated"}
    assert first.snapshot_id != second.snapshot_id
    assert first.element_ids != second.element_ids
    nodes = value["nodes"]
    assert isinstance(nodes, list)
    assert set(nodes[0]) == {"element_id", "role", "parent_id", "index", "enabled"}
    assert nodes[1]["parent_id"] == nodes[0]["element_id"]
    assert nodes[0]["parent_id"] is None
    nodes.clear()
    fresh = first.to_dict()["nodes"]
    assert isinstance(fresh, list)
    assert len(fresh) == len(tree.nodes)


@pytest.mark.parametrize(
    "identifier",
    ["SECRET", str(uuid4()).upper(), "00000000-0000-0000-0000-000000000000"],
)
def test_snapshot_rejects_bad_uuid(identifier: str) -> None:
    tree = NativeTree((NativeNode("window", None, 0, None),), truncated=False)
    with pytest.raises(ValueError, match="Invalid window contract"):
        WindowSnapshot(tree, identifier, (str(uuid4()),))
