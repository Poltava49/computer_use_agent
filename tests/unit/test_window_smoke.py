# Copyright 2026 Computer Use Agent contributors

import runpy
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

_SCRIPT = Path(__file__).parents[1] / "manual" / "window_smoke.py"
_ROOT = "00000000-0000-4000-8000-000000000001"
_CHILD = "00000000-0000-4000-8000-000000000002"
_ARGUMENT_ERROR = 2


def snapshot() -> dict[str, object]:
    return {
        "snapshot_id": "00000000-0000-4000-8000-000000000003",
        "ttl_ms": 10000,
        "truncated": False,
        "nodes": [
            {
                "element_id": _ROOT,
                "role": "window",
                "parent_id": None,
                "index": 0,
                "enabled": None,
            },
            {
                "element_id": _CHILD,
                "role": "button",
                "parent_id": _ROOT,
                "index": 0,
                "enabled": True,
            },
        ],
    }


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        {"writes": True},
        {"writes": 0.0},
        {"writes": 1},
        {"writes": 0, "secret": "SECRET"},
    ],
)
def test_independent_counter_requires_exact_zero(value: object) -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    validate = cast("Callable[[object], bool]", namespace["valid_state"])
    assert not validate(value)
    assert validate({"writes": 0})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("role", "SECRET"),
        ("index", True),
        ("parent_id", _CHILD),
        ("element_id", _ROOT),
        ("enabled", 1),
    ],
)
def test_smoke_rejects_malformed_or_private_nodes(field: str, value: object) -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    validate = cast("Callable[[object], set[str]]", namespace["validate_snapshot"])
    data = snapshot()
    nodes = cast("list[dict[str, object]]", data["nodes"])
    nodes[1][field] = value
    with pytest.raises(ValueError, match="window_smoke_validation_failed"):
        validate(data)


def test_smoke_validates_parent_links_and_unique_ids() -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    validate = cast("Callable[[object], set[str]]", namespace["validate_snapshot"])
    assert validate(snapshot()) == {
        _ROOT,
        _CHILD,
        "00000000-0000-4000-8000-000000000003",
    }


def test_smoke_rejects_text_field_descendants() -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    validate = cast("Callable[[object], set[str]]", namespace["validate_snapshot"])
    data = snapshot()
    nodes = cast("list[dict[str, object]]", data["nodes"])
    nodes[1]["role"] = "text_field"
    nodes.append(
        {
            "element_id": "00000000-0000-4000-8000-000000000004",
            "role": "other",
            "parent_id": _CHILD,
            "index": 0,
            "enabled": None,
        }
    )
    with pytest.raises(ValueError, match="window_smoke_validation_failed"):
        validate(data)


def test_smoke_requires_explicit_own_window_consent() -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    main = cast("Callable[[list[str]], None]", namespace["main"])
    with pytest.raises(SystemExit) as stopped:
        main(["--test-app", "/unused"])
    assert stopped.value.code == _ARGUMENT_ERROR
