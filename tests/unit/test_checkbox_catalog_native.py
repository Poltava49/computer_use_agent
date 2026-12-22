# Copyright 2026 Computer Use Agent contributors
import runpy
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import pytest

from computer_use_agent.checkbox_catalog_native import (
    CatalogEntry,
    CheckboxCatalogNative,
)
from computer_use_agent.selected_checkbox_native import API
from computer_use_agent.window_contracts import WindowReadError

if TYPE_CHECKING:
    from collections.abc import Callable


_SELECTED = 3
_SIBLING = 5
_SECOND = 2


class Fake(API, Protocol):
    attrs: dict[tuple[int, str], object]
    refs: dict[int, int]
    values: dict[int, object]
    elements: set[int]
    calls: list[tuple[str, tuple[object, ...]]]
    pid_override: dict[int, int]
    generation: tuple[int, int]
    value_reads: int
    writes: int
    checked: bool
    sibling_checked: bool

    def reorder(self) -> None: ...
    def replace(self) -> None: ...


def fake() -> Fake:
    path = Path(__file__).parents[1] / "fixtures" / "catalog_ffi.py"
    factory = cast("Callable[[], Fake]", runpy.run_path(str(path))["FakeAPI"])
    return factory()


def test_full_catalog_take_owns_exact_target() -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    assert catalog.scan() == (
        CatalogEntry(0, enabled=True),
        CatalogEntry(1, enabled=True),
    )
    assert not api.value_reads
    assert not api.writes
    api.reorder()
    target = catalog.take(0)
    catalog.close()
    assert target.read_value() is False
    target.set_value(desired=True)
    assert api.checked
    assert not api.sibling_checked
    assert int(api.writes) == 1
    target.close()
    assert not any(api.refs.values())


@pytest.mark.parametrize(
    "mutation", ["process", "window", "ancestor", "checkbox", "parent", "owner"]
)
def test_replacement_revokes_catalog(mutation: str) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    catalog.scan()
    if mutation == "process":
        api.generation = (101, 2)
    elif mutation == "window":
        api.attrs[1, "AXWindows"] = []
    elif mutation == "ancestor":
        api.attrs[2, "AXChildren"] = []
    elif mutation == "checkbox":
        api.replace()
    elif mutation == "parent":
        api.attrs[3, "AXParent"] = 2
    else:
        api.attrs[3, "AXWindow"] = 4
    with pytest.raises(WindowReadError, match="target_changed"):
        catalog.take(0)
    catalog.close()
    assert not any(api.refs.values())
    assert not api.writes


@pytest.mark.parametrize("index", [True, "0", -1, 2])
def test_take_is_strict_and_consumed(index: object) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    catalog.scan()
    with pytest.raises(WindowReadError):
        catalog.take(index)  # type: ignore[arg-type]
    with pytest.raises(WindowReadError, match="closed"):
        catalog.take(0)
    assert not any(api.refs.values())


def test_shared_constructor_scan_deadline() -> None:
    now = [0.0]
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api, clock=lambda: now[0])
    now[0] = 5.0
    with pytest.raises(WindowReadError, match="timeout"):
        catalog.scan()
    assert not any(api.refs.values())


def test_ttl_starts_at_scan_not_constructor() -> None:
    now = [0.0]
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api, clock=lambda: now[0])
    now[0] = 4.0
    catalog.scan()
    now[0] = 13.0
    target = catalog.take(0)
    target.close()
    assert not any(api.refs.values())


def test_ttl_boundary_frees_all_refs() -> None:
    now = [0.0]
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api, clock=lambda: now[0])
    catalog.scan()
    now[0] = 10.0
    with pytest.raises(WindowReadError, match="timeout"):
        catalog.take(0)
    assert not any(api.refs.values())


@pytest.mark.parametrize("foreign", [2, 4, 3])
def test_foreign_pid_before_children(foreign: int) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    api.calls.clear()
    api.pid_override[foreign] = 43
    with pytest.raises(WindowReadError, match="target_changed"):
        catalog.scan()
    assert not any(
        name == "AXUIElementGetAttributeValueCount" and args[0] == foreign
        for name, args in api.calls
    )
    assert not any(api.refs.values())


@pytest.mark.parametrize("kind", ["cycle", "repeat", "children", "candidates"])
def test_incomplete_catalog_never_publishes(kind: str) -> None:
    api = fake()
    if kind == "cycle":
        api.attrs[4, "AXChildren"] = [2]
    elif kind == "repeat":
        api.attrs[4, "AXChildren"] = [3, 3]
    elif kind == "children":
        api.attrs[4, "AXChildren"] = [3] * 17
    else:
        children = list(range(10, 19))
        api.attrs[4, "AXChildren"] = children
        for ref in children:
            api.elements.add(ref)
            api.values[ref] = f"checkbox{ref}"
            for name in ("AXRole", "AXParent", "AXWindow", "AXEnabled", "AXValue"):
                api.attrs[ref, name] = api.attrs[3, name]
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    with pytest.raises(WindowReadError):
        catalog.scan()
    assert not any(api.refs.values())
    assert not api.value_reads


def test_scan_once_and_no_inherited_read_bypass() -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    catalog.scan()
    with pytest.raises(WindowReadError, match="closed"):
        catalog.scan()
    assert not any(api.refs.values())


def test_close_drains_after_release_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    catalog.scan()
    original = api.call
    failed = [False]

    def call(name: str, *args: object) -> int:
        result = original(name, *args)
        if name == "CFRelease" and not failed[0]:
            failed[0] = True
            message = "PRIVATE_RELEASE_SECRET"
            raise RuntimeError(message)
        return result

    monkeypatch.setattr(api, "call", call)
    with pytest.raises(WindowReadError, match="unsupported") as caught:
        catalog.close()
    assert "PRIVATE" not in str(caught.value)
    assert not any(api.refs.values())
    catalog.close()


def test_scan_deadline_checked_after_temporary_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api, clock=lambda: now[0])
    clear = catalog._clear_temps  # noqa: SLF001 -- inject a failure at the owned temporary cleanup boundary.

    def cleanup() -> None:
        clear()
        now[0] = 5.0

    monkeypatch.setattr(catalog, "_clear_temps", cleanup)
    with pytest.raises(WindowReadError, match="timeout"):
        catalog.scan()
    assert not any(api.refs.values())


def test_take_ttl_checked_after_catalog_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api, clock=lambda: now[0])
    catalog.scan()
    close = catalog.close

    def cleanup() -> None:
        close()
        now[0] = 10.0

    monkeypatch.setattr(catalog, "close", cleanup)

    def take_and_cleanup() -> None:
        target = catalog.take(0)
        target.close()

    with pytest.raises(WindowReadError, match="timeout"):
        take_and_cleanup()
    assert not any(api.refs.values())


@pytest.mark.parametrize("kind", ["process", "window"])
def test_target_change_in_last_chain_validation_rejects(
    kind: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    original = api.call
    reads = [0]

    def call(name: str, *args: object) -> int:
        result = original(name, *args)
        if (
            name == "AXUIElementCopyAttributeValue"
            and args[0] == _SIBLING
            and api.values[cast("int", args[1])] == "AXWindow"
        ):
            reads[0] += 1
            if reads[0] == _SECOND:
                if kind == "process":
                    api.generation = (101, 2)
                else:
                    api.attrs[1, "AXWindows"] = []
        return result

    monkeypatch.setattr(api, "call", call)
    with pytest.raises(WindowReadError, match="target_changed"):
        catalog.scan()
    assert not any(api.refs.values())


def test_inherited_read_is_refused() -> None:
    api = fake()
    other = CheckboxCatalogNative(42, 0, consent=True, api=api)
    with pytest.raises(WindowReadError):
        other.read()
    assert not any(api.refs.values())


def test_temporary_cleanup_failure_drains_catalog(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    clear = catalog._clear_temps  # noqa: SLF001 -- inject a failure at the owned temporary cleanup boundary.
    original = api.call
    armed, failed = [False], [False]

    def call(name: str, *args: object) -> int:
        result = original(name, *args)
        if name == "CFRelease" and armed[0] and not failed[0]:
            failed[0] = True
            message = "PRIVATE_TEMP_RELEASE"
            raise RuntimeError(message)
        return result

    def cleanup() -> None:
        armed[0] = True
        clear()

    monkeypatch.setattr(api, "call", call)
    monkeypatch.setattr(catalog, "_clear_temps", cleanup)
    with pytest.raises(WindowReadError, match="unsupported"):
        catalog.scan()
    assert not any(api.refs.values())
    catalog.close()


def test_partial_retain_capture_is_released(monkeypatch: pytest.MonkeyPatch) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    original = api.call
    retains = [0]

    def call(name: str, *args: object) -> int:
        if name == "CFRetain" and args[0] == _SELECTED:
            retains[0] += 1
            if retains[0] == _SECOND:
                return 0
        return original(name, *args)

    monkeypatch.setattr(api, "call", call)
    with pytest.raises(WindowReadError, match="unsupported"):
        catalog.scan()
    assert not any(api.refs.values())


def test_array_release_failure_also_releases_attribute_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    original = api.call
    failed = [False]

    def call(name: str, *args: object) -> int:
        result = original(name, *args)
        if (
            name == "CFRelease"
            and isinstance(api.values[cast("int", args[0])], list)
            and not failed[0]
        ):
            failed[0] = True
            message = "PRIVATE_ARRAY_RELEASE"
            raise RuntimeError(message)
        return result

    monkeypatch.setattr(api, "call", call)
    with pytest.raises(WindowReadError, match="unsupported"):
        catalog.scan()
    assert not any(api.refs.values())


def test_scan_does_not_reset_constructor_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = fake()
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    before = len([name for name, _ in api.calls if name.startswith("AXUIElement")])
    monkeypatch.setattr("computer_use_agent.checkbox_catalog_native._MAX_CALLS", 1)
    with pytest.raises(WindowReadError, match="budget"):
        catalog.scan()
    after = len([name for name, _ in api.calls if name.startswith("AXUIElement")])
    assert before == after
    assert not any(api.refs.values())


@pytest.mark.parametrize(
    ("index", "enabled"), [(True, True), (-1, True), (8, True), (0, 1)]
)
def test_entry_is_strict(index: int, enabled: object) -> None:
    with pytest.raises(WindowReadError, match="unsupported"):
        CatalogEntry(index, enabled)  # type: ignore[arg-type]


def test_field_subtree_is_never_traversed() -> None:
    api = fake()
    api.attrs[3, "AXRole"] = "AXSecureTextField"
    api.attrs[3, "AXChildren"] = [2]
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    assert catalog.scan() == (CatalogEntry(0, enabled=True),)
    assert not api.value_reads
    catalog.close()
    assert not any(api.refs.values())


@pytest.mark.parametrize(
    ("pid", "index", "consent"),
    [
        (True, 0, True),
        (0, 0, True),
        (2147483648, 0, True),
        (42, True, True),
        (42, 64, True),
        (42, 0, False),
    ],
)
def test_invalid_local_selection_does_not_query_native(
    pid: int, index: int, *, consent: bool
) -> None:
    api = fake()
    with pytest.raises(WindowReadError, match="unsupported"):
        CheckboxCatalogNative(pid, index, consent=consent, api=api)
    assert not api.calls


def test_native_library_failure_is_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    def load() -> API:
        message = "PRIVATE_LIBRARY_PATH"
        raise OSError(message)

    monkeypatch.setattr(
        "computer_use_agent.checkbox_catalog_native.sys.platform", "darwin"
    )
    monkeypatch.setattr(
        "computer_use_agent.checkbox_catalog_native._WriteLibraries", load
    )
    with pytest.raises(WindowReadError, match="unsupported") as caught:
        CheckboxCatalogNative(42, 0, consent=True)
    assert "PRIVATE" not in str(caught.value)


def test_disabled_and_unknown_enabled_remain_nonwriting() -> None:
    api = fake()
    api.attrs[3, "AXEnabled"] = False
    api.attrs[5, "AXEnabled"] = "unknown"
    catalog = CheckboxCatalogNative(42, 0, consent=True, api=api)
    assert catalog.scan() == (
        CatalogEntry(0, enabled=False),
        CatalogEntry(1, enabled=None),
    )
    with pytest.raises(WindowReadError, match="unsupported"):
        catalog.take(0)
    assert not api.writes
    assert not api.value_reads
    assert not any(api.refs.values())
