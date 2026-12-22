# Copyright 2026 Computer Use Agent contributors
import runpy
from pathlib import Path

from computer_use_agent.checkbox_catalog_native import CheckboxCatalogNative


def test_remaining_seconds_has_no_io_or_extension() -> None:
    api = runpy.run_path(str(Path(__file__).parents[1] / "fixtures/catalog_ffi.py"))[
        "FakeAPI"
    ]()
    now = [0.0]
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api, clock=lambda: now[0])
    assert catalog.remaining_seconds == 0
    catalog.scan()
    api.calls.clear()
    now[0] = 4.0
    assert catalog.remaining_seconds == 10.0 - now[0]
    now[0] = 10.0
    assert catalog.remaining_seconds == 0
    assert not api.calls
    catalog.close()
    assert catalog.remaining_seconds == 0


def test_remaining_zero_after_take() -> None:
    namespace = runpy.run_path(
        str(Path(__file__).parents[1] / "fixtures/catalog_ffi.py")
    )
    api = namespace["FakeAPI"]()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    catalog.scan()
    target = catalog.take(0)
    api.calls.clear()
    assert catalog.remaining_seconds == 0
    assert not api.calls
    target.close()
