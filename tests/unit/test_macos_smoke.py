# Copyright 2026 Computer Use Agent contributors

import runpy
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable

_SCRIPT = Path(__file__).parents[1] / "manual" / "macos_smoke.py"
_ARGUMENT_ERROR = 2


@pytest.mark.parametrize("arguments", [[], ["--test-app", "/unused"]])
def test_smoke_requires_explicit_consent(arguments: list[str]) -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    main = cast("Callable[[list[str]], None]", namespace["main"])
    with pytest.raises(SystemExit) as stopped:
        main(arguments)
    assert stopped.value.code == _ARGUMENT_ERROR


@pytest.mark.parametrize(
    "value",
    [
        None,
        {"checked": True, "writes": True},
        {"checked": True, "writes": 1.0},
        {"checked": 1, "writes": 1},
        {"checked": True, "writes": 2},
        {"checked": False, "writes": 1},
        {"checked": True, "writes": 1, "extra": "private"},
    ],
)
def test_smoke_rejects_unconfirmed_external_counter(value: object) -> None:
    namespace = runpy.run_path(str(_SCRIPT))
    validate = cast("Callable[[object], bool]", namespace["valid_state"])
    assert not validate(value)
    assert validate({"checked": True, "writes": 1})
