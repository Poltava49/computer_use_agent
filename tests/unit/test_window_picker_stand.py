# Copyright 2026 Computer Use Agent contributors
"""Synthetic application identities must not collide with the selected process."""

import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.mark.parametrize("pid", [42, 43])
def test_fixture_selected_pid_has_independent_neighbor(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pid: int
) -> None:
    monkeypatch.syspath_prepend(str(_FIXTURES))
    monkeypatch.setattr(
        sys, "argv", ["fixture", "unused", str(tmp_path / "count"), "normal", str(pid)]
    )
    module = runpy.run_path(str(_FIXTURES / "window_picker_stand.py"))
    owner = module["Harness"]()
    apps = owner.applications()
    assert apps[0].pid == pid
    assert apps[1].pid != pid
    assert len({app.pid for app in apps}) == len(apps)
    assert set(owner.api.generations) == {app.pid for app in apps}
    with (
        owner.stack,
        patch.object(owner.api, "applications", owner.applications),
        patch.object(owner.api, "call", owner.call),
    ):
        catalog = owner.catalog()
        reader = None
        try:
            assert len(catalog.scan_apps()) == len(apps)
            windows = catalog.select_app(0)
            assert windows
            reader = catalog.take(0)
            assert [node.role for node in reader.read().nodes] == ["window", "button"]
        finally:
            if reader is not None:
                reader.close()
            catalog.close()
    assert not any(owner.api.refs.values())
