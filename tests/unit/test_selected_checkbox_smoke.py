# Copyright 2026 Computer Use Agent contributors

import runpy
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

_SCRIPT = Path(__file__).parents[1] / "manual" / "selected_checkbox_smoke.py"
_ARGUMENT_ERROR = 2


def state() -> dict[str, object]:
    return {
        "selected_checked": True,
        "sibling_checked": False,
        "selected_writes": 1,
        "sibling_writes": 0,
        "forbidden_actions": 0,
    }


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("selected_checked", 1),
        ("selected_checked", False),
        ("sibling_checked", True),
        ("selected_writes", True),
        ("selected_writes", 2),
        ("sibling_writes", 1),
        ("forbidden_actions", 1),
        ("sibling_writes", 0.0),
    ],
)
def test_smoke_rejects_unconfirmed_or_extra_effects(key: str, value: object) -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    valid = cast("Callable[[object], bool]", namespace["valid_state"])
    data = state()
    assert valid(data)
    data[key] = value
    assert not valid(data)


def test_smoke_rejects_private_or_missing_counter_data() -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    valid = cast("Callable[[object], bool]", namespace["valid_state"])
    assert not valid(None)
    assert not valid({})
    assert not valid({**state(), "private": "SECRET"})


def test_smoke_requires_own_window_consent() -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    main = cast("Callable[[list[str]], None]", namespace["main"])
    with pytest.raises(SystemExit) as stopped:
        main(["--test-app", "/unused"])
    assert stopped.value.code == _ARGUMENT_ERROR
