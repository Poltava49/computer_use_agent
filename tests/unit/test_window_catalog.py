# Copyright 2026 Computer Use Agent contributors
import importlib.util
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from window_picker_ffi import FakeAPI


import pytest

from computer_use_agent.window_catalog_native import LocalWindowCatalog
from computer_use_agent.window_contracts import WindowReadError
from computer_use_agent.window_native import NativeWindowReader
from computer_use_agent.window_picker_contracts import Application, PickerEntry

_COUNT = 2
_SELECTED = 2
_REMAINING = 23.0
_UNSELECTED_WINDOW = 6


def api() -> "FakeAPI":
    base = Path(__file__).parents[1] / "fixtures/catalog_ffi.py"
    base_spec = importlib.util.spec_from_file_location("catalog_ffi", base)
    assert base_spec is not None
    assert base_spec.loader is not None
    base_module = importlib.util.module_from_spec(base_spec)
    sys.modules["catalog_ffi"] = base_module
    base_spec.loader.exec_module(base_module)
    spec = importlib.util.spec_from_file_location(
        "picker_ffi", Path(__file__).parents[1] / "fixtures/window_picker_ffi.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("FakeAPI", module.FakeAPI())


def test_exact_adoption_and_cleanup() -> None:
    boundary = api()
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    assert len(catalog.scan_apps()) == _COUNT
    assert len(catalog.select_app(0)) == _COUNT
    boundary.attrs[1, "AXWindows"] = [6, 2]
    reader = catalog.take(0)
    assert reader._window == _SELECTED  # noqa: SLF001 -- verify exact retained object.
    assert reader.read().nodes[0].role == "window"
    reader.close()
    assert all(v == 0 for v in boundary.refs.values())


@pytest.mark.parametrize("bad", [True, -1, 64, 1.0, "0"])
def test_bad_selection_closes(bad: object) -> None:
    boundary = api()
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    catalog.scan_apps()
    with pytest.raises(WindowReadError):
        catalog.select_app(cast("int", bad))
    assert all(v == 0 for v in boundary.refs.values())


@pytest.mark.parametrize(
    ("cls", "args"),
    [
        (Application, (True, "x")),
        (Application, (0, "x")),
        (PickerEntry, (64, "x")),
        (PickerEntry, (0, "")),
        (PickerEntry, (0, "x" * 65)),
    ],
)
def test_strict_entries(
    cls: type[Application] | type[PickerEntry], args: tuple[int, str]
) -> None:
    with pytest.raises(ValueError, match="invalid_picker_entry"):
        cls(*args)


@pytest.mark.parametrize(
    "mutation", ["replace", "reuse", "foreign", "duplicate", "role", "denied"]
)
def test_mutated_target_never_adopted(mutation: str) -> None:
    boundary = api()
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    catalog.scan_apps()
    catalog.select_app(0)
    if mutation == "replace":
        boundary.attrs[1, "AXWindows"] = [6]
    elif mutation == "reuse":
        boundary.generations[42] = (999, 1)
    elif mutation == "foreign":
        boundary.pids[2] = 43
    elif mutation == "duplicate":
        boundary.attrs[1, "AXWindows"] = [2, 2]
    elif mutation == "role":
        boundary.attrs[2, "AXRole"] = "AXButton"
    else:
        boundary.permission = False
    with pytest.raises(WindowReadError):
        catalog.take(0)
    assert all(v == 0 for v in boundary.refs.values())
    with pytest.raises(WindowReadError):
        catalog.take(0)


@pytest.mark.parametrize(
    "phase", ["apps", "windows", "after_adoption", "after_cleanup"]
)
def test_expiration_never_publishes_late_reader(
    phase: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [0.0]
    boundary = api()
    catalog = LocalWindowCatalog(consent=True, api=boundary, clock=lambda: now[0])
    catalog.scan_apps()
    if phase == "apps":
        now[0] = 30.0
        with pytest.raises(WindowReadError):
            catalog.select_app(0)
    else:
        catalog.select_app(0)
        if phase == "windows":
            now[0] = 30.0
        else:
            name = "_adopt_retained" if phase == "after_adoption" else "close"
            if phase == "after_adoption":
                original = NativeWindowReader._adopt_retained  # noqa: SLF001 -- exact adoption timing seam.

                def adopt(**kwargs: object) -> NativeWindowReader:
                    value = original(**kwargs)  # type: ignore[arg-type]
                    now[0] = 30.0
                    return value

                monkeypatch.setattr(NativeWindowReader, name, adopt)
            else:
                close = catalog.close

                def late_close() -> None:
                    close()
                    now[0] = 30.0

                monkeypatch.setattr(catalog, name, late_close)
        with pytest.raises(WindowReadError):
            catalog.take(0)
    assert catalog.remaining_seconds == 0
    assert all(v == 0 for v in boundary.refs.values())


def test_remaining_does_not_read_native_or_extend() -> None:
    boundary = api()
    now = [0.0]
    catalog = LocalWindowCatalog(consent=True, api=boundary, clock=lambda: now[0])
    assert catalog.remaining_seconds == 0
    catalog.scan_apps()
    calls = list(boundary.calls)
    now[0] = 7.0
    assert catalog.remaining_seconds == _REMAINING
    assert boundary.calls == calls
    catalog.close()


def test_cleanup_attempts_remaining_refs_after_release_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = api()
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    catalog.scan_apps()
    catalog.select_app(0)
    original = boundary.call
    releases = []

    def call(name: str, *args: object) -> int:
        value = original(name, *args)
        if name == "CFRelease":
            releases.append(args[0])
            if len(releases) == 1:
                raise OSError
        return value

    monkeypatch.setattr(boundary, "call", call)
    with pytest.raises(WindowReadError):
        catalog.close()
    assert set(releases) == {1, 2, 6}
    assert all(v == 0 for v in boundary.refs.values())
    catalog.close()


def test_native_reader_cleanup_attempts_every_owned_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = api()
    reader = NativeWindowReader(42, 0, consent=True, api=boundary)
    original = boundary.call
    released = []

    def call(name: str, *args: object) -> int:
        value = original(name, *args)
        if name == "CFRelease":
            released.append(args[0])
            if len(released) == 1:
                raise OSError
        return value

    monkeypatch.setattr(boundary, "call", call)
    with pytest.raises(WindowReadError):
        reader.close()
    assert set(released) == {1, 2}
    assert all(v == 0 for v in boundary.refs.values())
    reader.close()


def test_failed_array_release_still_releases_attribute_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = api()
    original = boundary.call
    failed: list[object] = []

    def call(name: str, *args: object) -> int:
        value = original(name, *args)
        if (
            name == "CFRelease"
            and not failed
            and isinstance(boundary.values[cast("int", args[0])], list)
        ):
            failed.append(args[0])
            raise OSError
        return value

    monkeypatch.setattr(boundary, "call", call)
    with pytest.raises(WindowReadError):
        NativeWindowReader(42, 0, consent=True, api=boundary)
    assert failed
    assert all(v == 0 for v in boundary.refs.values())


@pytest.mark.parametrize("badref", [1, 2])
def test_adoption_partial_retain_failure_keeps_borrowed_refs(
    monkeypatch: pytest.MonkeyPatch, badref: int
) -> None:
    boundary = api()
    boundary.own(1)
    boundary.own(2)
    original = boundary.call

    def call(name: str, *args: object) -> int:
        if name == "CFRetain" and args[0] == badref:
            return 0
        return original(name, *args)

    monkeypatch.setattr(boundary, "call", call)
    with pytest.raises(WindowReadError):
        NativeWindowReader._adopt_retained(  # noqa: SLF001 -- trusted ownership boundary failure injection.
            pid=42, incarnation=(100, 1), app=1, window=2, api=boundary
        )
    assert boundary.refs[1] == 1
    assert boundary.refs[2] == 1
    original("CFRelease", 1)
    original("CFRelease", 2)
    assert all(v == 0 for v in boundary.refs.values())


@pytest.mark.parametrize("phase", ["scan", "select", "take", "read"])
def test_state_misuse_permanently_closes_catalog(phase: str) -> None:
    boundary = api()
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    catalog.scan_apps()
    if phase == "select":
        catalog.select_app(0)
    actions = {
        "scan": catalog.scan_apps,
        "select": lambda: catalog.select_app(0),
        "take": lambda: catalog.take(0),
        "read": catalog.read,
    }
    with pytest.raises(WindowReadError):
        actions[phase]()
    assert catalog.remaining_seconds == 0
    assert all(v == 0 for v in boundary.refs.values())


@pytest.mark.parametrize("mutation", ["duplicate", "foreign", "role"])
def test_bad_window_catalog_never_publishes(mutation: str) -> None:
    boundary = api()
    if mutation == "duplicate":
        boundary.attrs[1, "AXWindows"] = [2, 2]
    elif mutation == "foreign":
        boundary.pids[2] = 43
    else:
        boundary.attrs[2, "AXRole"] = "AXButton"
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    catalog.scan_apps()
    with pytest.raises(WindowReadError):
        catalog.select_app(0)
    assert all(v == 0 for v in boundary.refs.values())


def test_empty_and_long_window_titles_use_bounded_fallback() -> None:
    boundary = api()
    boundary.attrs[2, "AXTitle"] = ""
    boundary.attrs[6, "AXTitle"] = "x" * 100
    catalog = LocalWindowCatalog(consent=True, api=boundary)
    catalog.scan_apps()
    entries = catalog.select_app(0)
    assert entries == (PickerEntry(0, "Window 1"), PickerEntry(1, "x" * 64))
    catalog.close()


def test_constructor_temp_cleanup_failure_releases_app_and_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    boundary = api()
    original = boundary.call
    failed: list[object] = []

    def call(name: str, *args: object) -> int:
        value = original(name, *args)
        if (
            name == "CFRelease"
            and args[0] == _UNSELECTED_WINDOW
            and boundary.refs[_UNSELECTED_WINDOW] == 0
            and not failed
        ):
            failed.append(args[0])
            raise OSError
        return value

    monkeypatch.setattr(boundary, "call", call)
    with pytest.raises(WindowReadError):
        NativeWindowReader(42, 0, consent=True, api=boundary)
    assert failed
    assert all(value == 0 for value in boundary.refs.values())
