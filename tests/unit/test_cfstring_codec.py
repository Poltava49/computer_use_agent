# Copyright 2026 Computer Use Agent contributors

from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import traceback
from dataclasses import dataclass
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

import computer_use_agent.cfstring_codec as facade
import computer_use_agent.cfstring_ffi as ffi
import computer_use_agent.cfstring_refs as refs
import computer_use_agent.cfstring_units as pure
from computer_use_agent.cfstring_codec import CFStringCodec
from computer_use_agent.cfstring_units import (
    CFStringCodecError,
    decode_units,
    encode_desired_units,
)

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path


@dataclass
class Node:
    units: tuple[int, ...]
    kind: int = 7
    refs: int = 1
    mutable: bool = False


TWO_RELEASES = 2
MAX_ENCODE_UNITS = 8192
_UNCHANGED = object()
READ_SCALARS = 65536
READ_UNITS = 131072


class FakeAPI:
    def __init__(self) -> None:
        self.nodes: dict[int, Node] = {}
        self.next_ref = 100
        self.releases: list[int] = []
        self.calls: list[str] = []
        self.alias_copy = False
        self.copy_hook: Callable[[], None] | None = None
        self.get_hook: Callable[[], None] | None = None
        self.release_failure = False
        self.length_override: object = _UNCHANGED
        self.copy_result: object = _UNCHANGED
        self.create_result: object = _UNCHANGED
        self.partial_failure = False
        self.release_hook: Callable[[], None] | None = None

    def new(self, units: tuple[int, ...]) -> int:
        self.next_ref += 1
        self.nodes[self.next_ref] = Node(units)
        return self.next_ref

    def string_type_id(self) -> int:
        self.calls.append("string_type")
        return 7

    def type_id(self, reference: int) -> int:
        self.calls.append("type")
        return self.nodes[reference].kind

    def create(self, units: tuple[int, ...]) -> int | None:
        self.calls.append("create")
        return (
            cast("int | None", self.create_result)
            if self.create_result is not _UNCHANGED
            else self.new(units)
        )

    def copy(self, reference: int) -> int | None:
        self.calls.append("copy")
        if self.copy_result is not _UNCHANGED:
            return cast("int | None", self.copy_result)
        node = self.nodes[reference]
        if self.alias_copy and not node.mutable:
            node.refs += 1
            result = reference
        else:
            result = self.new(tuple(node.units))
        if self.copy_hook:
            self.copy_hook()
        return result

    def length(self, reference: int) -> int:
        self.calls.append("length")
        return (
            cast("int", self.length_override)
            if self.length_override is not _UNCHANGED
            else len(self.nodes[reference].units)
        )

    def characters(
        self, reference: int, length: int, buffer: ctypes.Array[ctypes.c_ushort]
    ) -> None:
        self.calls.append("characters")
        if self.get_hook:
            self.get_hook()
        for position, unit in enumerate(self.nodes[reference].units[:length]):
            buffer[position] = unit
            if self.partial_failure:
                message = "private-buffer-content"
                raise OSError(message)

    def release(self, reference: int) -> None:
        self.calls.append("release")
        self.releases.append(reference)
        self.nodes[reference].refs -= 1
        if self.release_hook:
            self.release_hook()
        if self.release_failure:
            message = "private-native-address"
            raise OSError(message)


@pytest.mark.parametrize(
    "text",
    ["", "\x00A\x00", "\ufeff\ufffe\uffff", "e\u0301🦊\r\n", "A\x00B", "\r", "\n"],
)
def test_exact_roundtrip(text: str) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired(text)
    with owner.borrow() as borrowed:
        assert codec.decode(borrowed) == text
    owner.close()
    owner.close()
    assert all(node.refs == 0 for node in api.nodes.values())
    assert len(api.releases) == len(api.nodes)


def test_copy_alias_has_independent_ownership() -> None:
    api = FakeAPI()
    api.alias_copy = True
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    with owner.borrow() as borrowed:
        assert codec.decode(borrowed) == "data"
        assert next(iter(api.nodes.values())).refs == 1
    owner.close()
    assert len(api.nodes) == 1
    assert len(api.releases) == TWO_RELEASES
    assert api.releases[0] == api.releases[1]


def test_strict_surrogate_and_bounds() -> None:
    for units in ((0xD800,), (0xDC00,), (0xDC00, 0xD800), (0xD800, 0xD800)):
        with pytest.raises(CFStringCodecError):
            decode_units(units)
    assert decode_units((0xD83E, 0xDD8A)) == "🦊"
    with pytest.raises(CFStringCodecError):
        encode_desired_units("\ud800")
    assert len(encode_desired_units("🦊" * 4096)) == MAX_ENCODE_UNITS
    with pytest.raises(CFStringCodecError):
        encode_desired_units("a" * 4097)


def test_owned_mint_allocation_failure_releases_created_ref(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)

    def no_lock() -> None:
        raise MemoryError

    monkeypatch.setattr(refs, "RLock", no_lock)
    with pytest.raises(CFStringCodecError) as error:
        codec.encode_desired("data")
    assert error.value.reason == "native_error"
    assert len(api.releases) == 1
    assert next(iter(api.nodes.values())).refs == 0


def test_owned_mint_cleanup_failure_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    api.release_failure = True
    codec = CFStringCodec(api)

    def no_lock() -> None:
        raise MemoryError

    monkeypatch.setattr(refs, "RLock", no_lock)
    with pytest.raises(CFStringCodecError) as error:
        codec.encode_desired("data")
    assert error.value.reason == "cleanup_failed"
    assert len(api.releases) == 1


def test_failed_borrow_allocation_rolls_back_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")

    def no_view(target: object) -> None:
        raise MemoryError

    monkeypatch.setattr(refs, "object", SimpleNamespace(__new__=no_view), raising=False)
    with pytest.raises(CFStringCodecError) as error, owner.borrow():
        pytest.fail("failed allocation entered lease")
    assert error.value.reason == "native_error"
    owner.close()
    assert len(api.releases) == 1
    assert next(iter(api.nodes.values())).refs == 0


@pytest.mark.parametrize("value", [None, b"data", 1, True, ["a"]])
def test_invalid_desired_has_no_ffi_calls(value: object) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    with pytest.raises(CFStringCodecError) as error:
        codec.encode_desired(cast("str", value))
    assert error.value.reason == "invalid_input"
    assert api.calls == []


@pytest.mark.parametrize("units", [[], (True,), (-1,), (65536,), (1.0,), (None,)])
def test_invalid_unit_types(units: object) -> None:
    with pytest.raises(CFStringCodecError):
        decode_units(cast("tuple[int, ...]", units))


@pytest.mark.parametrize("result", [None, 0, False, True, 1.0, "101", -1, 1 << 64])
@pytest.mark.parametrize("operation", ["create", "copy"])
def test_malformed_ref_results_never_dereferenced_or_released(
    result: object, operation: str
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    source = codec.encode_desired("data") if operation == "copy" else None
    api.calls.clear()
    if operation == "create":
        api.create_result = result
        with pytest.raises(CFStringCodecError):
            codec.encode_desired("data")
    else:
        api.copy_result = result
        assert source is not None
        with source.borrow() as borrowed, pytest.raises(CFStringCodecError):
            codec.decode(borrowed)
    assert api.releases == []
    if operation == "create":
        assert api.calls == ["create"]
    else:
        assert api.calls == ["type", "string_type", "copy"]
        assert source is not None
        source.close()


@pytest.mark.parametrize("length", [-1, 131073, True, 1.0, None])
def test_length_refusal_precedes_buffer_allocation(
    length: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    allocations: list[int] = []

    class BufferSpy:
        def __mul__(self, size: int) -> type[ctypes.Array[ctypes.c_ushort]]:
            allocations.append(size)
            return ctypes.c_ushort * size

    monkeypatch.setattr(facade, "UniChar", BufferSpy())
    api.length_override = length
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError):
        codec.decode(borrowed)
    assert allocations == []
    assert "characters" not in api.calls
    assert len(api.releases) == 1
    owner.close()


@pytest.mark.parametrize(
    "case", ["max_supplementary", "too_many_bmp", "too_many_units"]
)
def test_decode_scalar_and_unit_limits_are_separate(case: str) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("seed")
    node = next(iter(api.nodes.values()))
    node.mutable = True
    if case == "max_supplementary":
        node.units = (0xD83E, 0xDD8A) * READ_SCALARS
    elif case == "too_many_bmp":
        node.units = (65,) * (READ_SCALARS + 1)
    else:
        node.units = (65,) * (READ_UNITS + 1)
    with owner.borrow() as borrowed:
        if case == "max_supplementary":
            result = codec.decode(borrowed)
            assert len(result) == READ_SCALARS
            assert result == "🦊" * READ_SCALARS
        else:
            with pytest.raises(CFStringCodecError) as error:
                codec.decode(borrowed)
            assert error.value.reason == "limit"
    owner.close()
    assert all(value.refs == 0 for value in api.nodes.values())


def test_mutable_source_changes_after_copy_do_not_change_snapshot() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("original")
    original = next(iter(api.nodes.values()))
    original.mutable = True

    def edit() -> None:
        original.units = encode_desired_units("changed")

    api.copy_hook = edit
    with owner.borrow() as borrowed:
        assert codec.decode(borrowed) == "original"
    owner.close()


def test_nested_borrows_and_reentrant_close_are_safe() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    with owner.borrow() as first:
        with owner.borrow() as second:
            with pytest.raises(CFStringCodecError) as error:
                owner.close()
            assert error.value.reason == "busy"
            assert api.releases == []
            assert codec.decode(second) == "data"
        before = len(api.calls)
        with pytest.raises(CFStringCodecError):
            codec.decode(second)
        assert len(api.calls) == before
        assert codec.decode(first) == "data"
    owner.close()


@pytest.mark.parametrize("phase", ["copy", "get", "release"])
def test_reentrant_native_callback_cannot_close_early(phase: str) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    reasons: list[str] = []

    def reenter() -> None:
        before = len(api.releases)
        with pytest.raises(CFStringCodecError) as error:
            owner.close()
        reasons.append(error.value.reason)
        assert len(api.releases) == before
        if phase == "release":
            with pytest.raises(CFStringCodecError), owner.borrow():
                pytest.fail("closing owner issued borrow")

    if phase == "copy":
        api.copy_hook = reenter
    elif phase == "get":
        api.get_hook = reenter
    else:
        api.release_hook = reenter
    if phase != "release":
        with owner.borrow() as view:
            assert codec.decode(view) == "data"
    owner.close()
    assert reasons == ["busy"]
    assert all(node.refs == 0 for node in api.nodes.values())


def test_release_after_decrement_failure_never_retries() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    api.release_failure = True
    for _ in range(2):
        with pytest.raises(CFStringCodecError) as error:
            owner.close()
        assert error.value.reason == "cleanup_failed"
    assert len(api.releases) == 1
    assert next(iter(api.nodes.values())).refs == 0
    with pytest.raises(CFStringCodecError), owner.borrow():
        pytest.fail("failed owner issued a lease")


def test_primary_and_cleanup_errors_report_cleanup_failed() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    api.partial_failure = True
    api.release_failure = True
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as error:
        codec.decode(borrowed)
    assert error.value.reason == "cleanup_failed"
    assert len(api.releases) == 1
    api.release_failure = False
    owner.close()


def test_partial_fill_error_never_returns_a_prefix() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("private-data")
    api.partial_failure = True
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as captured:
        codec.decode(borrowed)
    assert captured.value.reason == "native_error"
    rendered = "".join(traceback.format_exception(captured.value))
    assert "private-buffer-content" not in rendered
    assert "private-data" not in repr(owner)
    assert len(api.releases) == 1
    owner.close()


def test_buffer_allocation_error_is_closed_and_snapshot_released(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")

    class NoBuffer:
        def __mul__(self, size: int) -> None:
            raise MemoryError

    monkeypatch.setattr(facade, "UniChar", NoBuffer())
    with owner.borrow() as view, pytest.raises(CFStringCodecError) as error:
        codec.decode(view)
    assert error.value.reason == "native_error"
    assert len(api.releases) == 1
    owner.close()


def test_tuple_allocation_error_is_closed_and_snapshot_released(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")

    def no_tuple(value: object) -> None:
        raise MemoryError

    monkeypatch.setattr(facade, "tuple", no_tuple, raising=False)
    with owner.borrow() as view, pytest.raises(CFStringCodecError) as error:
        codec.decode(view)
    assert error.value.reason == "native_error"
    assert len(api.releases) == 1
    owner.close()


def test_encode_allocation_error_is_closed_before_native_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)

    def no_tuple(value: object) -> None:
        raise MemoryError

    monkeypatch.setattr(pure, "tuple", no_tuple, raising=False)
    with pytest.raises(CFStringCodecError) as error:
        codec.encode_desired("data")
    assert error.value.reason == "native_error"
    assert api.calls == []


def test_copy_mint_failure_releases_snapshot_but_not_source(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")

    def no_lock() -> None:
        raise MemoryError

    monkeypatch.setattr(refs, "RLock", no_lock)
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as error:
        codec.decode(borrowed)
    assert error.value.reason == "native_error"
    assert len(api.releases) == 1
    assert next(iter(api.nodes.values())).refs == 1
    owner.close()
    assert all(node.refs == 0 for node in api.nodes.values())


def test_other_thread_close_waits_for_active_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    waiting = threading.Event()
    original_lock = owner._lock  # noqa: SLF001
    main_thread = threading.get_ident()

    class TrackedLock:
        def __enter__(self) -> None:
            if threading.get_ident() != main_thread:
                waiting.set()
            original_lock.acquire()

        def __exit__(self, *args: object) -> None:
            original_lock.release()

    monkeypatch.setattr(owner, "_lock", TrackedLock())
    with owner.borrow() as view:
        closer = threading.Thread(target=owner.close)
        closer.start()
        assert waiting.wait(timeout=2)
        assert api.releases == []
        assert codec.decode(view) == "data"
        assert next(iter(api.nodes.values())).refs == 1
    closer.join(timeout=2)
    assert not closer.is_alive()
    assert all(node.refs == 0 for node in api.nodes.values())


def test_cross_thread_and_cross_backend_views_refuse_before_native_calls() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    other = CFStringCodec(api)
    owner = codec.encode_desired("data")
    failures: list[str] = []
    with owner.borrow() as borrowed:
        before = len(api.calls)
        with pytest.raises(CFStringCodecError):
            other.decode(borrowed)

        def wrong_thread() -> None:
            try:
                codec.decode(borrowed)
            except CFStringCodecError as error:
                failures.append(error.reason)

        thread = threading.Thread(target=wrong_thread)
        thread.start()
        thread.join(timeout=2)
        assert not thread.is_alive()
        assert failures == ["invalid_reference"]
        assert len(api.calls) == before
    owner.close()


@pytest.mark.parametrize("operation", ["create", "copy"])
def test_valid_owned_wrong_type_releases_once(operation: str) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data") if operation == "copy" else None
    wrong = api.new(())
    api.nodes[wrong].kind = 9
    if operation == "create":
        api.create_result = wrong
        with pytest.raises(CFStringCodecError) as error:
            codec.encode_desired("data")
    else:
        api.copy_result = wrong
        assert owner is not None
        with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as error:
            codec.decode(borrowed)
    assert error.value.reason == "wrong_type"
    assert api.releases == [wrong]
    if owner is not None:
        owner.close()
    assert all(node.refs == 0 for node in api.nodes.values())


def test_wrong_source_type_does_not_copy_or_release_borrowed() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    next(iter(api.nodes.values())).kind = 9
    api.calls.clear()
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as error:
        codec.decode(borrowed)
    assert error.value.reason == "wrong_type"
    assert api.calls == ["type", "string_type"]
    assert api.releases == []
    owner.close()


def test_release_interrupt_remains_interrupt_and_cannot_retry() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")

    def interrupt() -> None:
        raise KeyboardInterrupt

    api.release_hook = interrupt
    with pytest.raises(KeyboardInterrupt):
        owner.close()
    with pytest.raises(CFStringCodecError) as error:
        owner.close()
    assert error.value.reason == "cleanup_failed"
    assert len(api.releases) == 1


def test_decode_byte_allocation_error_is_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")

    def no_bytes() -> None:
        raise MemoryError

    monkeypatch.setattr(pure, "bytearray", no_bytes, raising=False)
    with owner.borrow() as view, pytest.raises(CFStringCodecError) as error:
        codec.decode(view)
    assert error.value.reason == "native_error"
    assert len(api.releases) == 1
    owner.close()


class FunctionSpy:
    def __init__(self, result: object) -> None:
        self.result = result
        self.argtypes: object = None
        self.restype: object = None
        self.calls: list[tuple[object, ...]] = []

    def __call__(self, *arguments: object) -> object:
        self.calls.append(arguments)
        return self.result


class LibrarySpy:
    def __init__(self) -> None:
        self.functions = {
            name: FunctionSpy(value)
            for name, value in {
                "CFStringGetTypeID": 7,
                "CFGetTypeID": 7,
                "CFStringCreateWithCharacters": 101,
                "CFStringCreateCopy": 102,
                "CFStringGetLength": 0,
                "CFStringGetCharacters": None,
                "CFRelease": None,
            }.items()
        }

    def __getattr__(self, name: str) -> FunctionSpy:
        return self.functions[name]


def fake_native(monkeypatch: pytest.MonkeyPatch) -> tuple[LibrarySpy, ffi.CFStringAPI]:
    library = LibrarySpy()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ctypes, "CDLL", lambda _path: library)
    return library, ffi.load_native_api()


def test_native_abi_and_empty_buffer_sentinel(monkeypatch: pytest.MonkeyPatch) -> None:
    library, api = fake_native(monkeypatch)
    api.create(())
    call = library.functions["CFStringCreateWithCharacters"].calls[0]
    assert call[0] is None
    assert call[2] == 0
    assert len(cast("ctypes.Array[ctypes.c_ushort]", call[1])) == 1
    assert library.functions["CFStringGetLength"].restype is ctypes.c_long
    assert library.functions["CFGetTypeID"].restype is ctypes.c_ulong
    getter = library.functions["CFStringGetCharacters"]
    assert getter.argtypes == [
        ctypes.c_void_p,
        ffi.CFRange,
        ctypes.POINTER(ctypes.c_ushort),
    ]
    assert getter.restype is None
    assert library.functions["CFRelease"].restype is None
    buffer = (ctypes.c_ushort * 2)()
    api.characters(101, 2, buffer)
    range_value = getter.calls[0][1]
    assert type(range_value) is ffi.CFRange
    assert (range_value.location, range_value.length) == (0, 2)


@pytest.mark.parametrize("symbol", ["CFGetTypeID", "CFStringGetTypeID"])
@pytest.mark.parametrize("value", [True, 1.0, -1, 0, 1 << 64])
def test_native_type_ids_are_not_coerced_and_respect_unsigned_width(
    symbol: str,
    value: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    library, api = fake_native(monkeypatch)
    library.functions[symbol].result = value
    codec = CFStringCodec(api)
    with pytest.raises(CFStringCodecError) as error:
        codec.encode_desired("data")
    assert error.value.reason == "native_error"
    assert len(library.functions["CFRelease"].calls) == 1


@pytest.mark.parametrize("value", [True, 1.0, -1, 131073])
def test_native_length_is_not_coerced(
    value: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    library, api = fake_native(monkeypatch)
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    library.functions["CFStringGetLength"].result = value
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError):
        codec.decode(borrowed)
    assert library.functions["CFStringGetCharacters"].calls == []
    assert len(library.functions["CFRelease"].calls) == 1
    owner.close()


def test_unsupported_factory_does_not_load_library(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    loaded: list[str] = []
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ctypes, "CDLL", loaded.append)
    with pytest.raises(CFStringCodecError) as error:
        facade.load_native_codec()
    assert error.value.reason == "unavailable"
    assert loaded == []


def test_copy_mint_cleanup_failure_takes_priority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data")
    api.release_failure = True

    def no_lock() -> None:
        raise MemoryError

    monkeypatch.setattr(refs, "RLock", no_lock)
    with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as error:
        codec.decode(borrowed)
    assert error.value.reason == "cleanup_failed"
    assert len(api.releases) == 1
    api.release_failure = False
    owner.close()
    assert all(node.refs == 0 for node in api.nodes.values())


def test_exact_builtin_types_only() -> None:
    class StringSubclass(str):
        __slots__ = ()

    class TupleSubclass(tuple[int, ...]):
        __slots__ = ()

    class IntegerSubclass(int):
        pass

    with pytest.raises(CFStringCodecError):
        encode_desired_units(StringSubclass("data"))
    with pytest.raises(CFStringCodecError):
        decode_units(TupleSubclass((65,)))
    with pytest.raises(CFStringCodecError):
        decode_units((IntegerSubclass(65),))


def test_public_wrappers_cannot_adopt_addresses() -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    with pytest.raises(CFStringCodecError):
        refs.OwnedCFString()
    with pytest.raises(CFStringCodecError):
        refs.BorrowedCFRef()
    with pytest.raises(CFStringCodecError):
        codec.decode(cast("refs.BorrowedCFRef", 101))
    assert api.calls == []


@pytest.mark.parametrize("phase", ["create", "copy", "length"])
def test_native_ordinary_failure_has_closed_error_and_balanced_refs(
    phase: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api = FakeAPI()
    codec = CFStringCodec(api)
    owner = codec.encode_desired("data") if phase != "create" else None

    def fail_native(*args: object) -> None:
        message = "private-api-error-marker"
        raise OSError(message)

    monkeypatch.setattr(api, phase, fail_native)
    if owner is None:
        with pytest.raises(CFStringCodecError) as error:
            codec.encode_desired("data")
    else:
        with owner.borrow() as borrowed, pytest.raises(CFStringCodecError) as error:
            codec.decode(borrowed)
    assert error.value.reason == "native_error"
    assert "private-api-error-marker" not in "".join(
        traceback.format_exception(error.value)
    )
    if owner is not None:
        owner.close()
    assert all(node.refs == 0 for node in api.nodes.values())


def test_module_import_never_loads_native_library(tmp_path: Path) -> None:
    script = """
import ctypes

def forbidden(*args, **kwargs):
    raise AssertionError("native library loaded at import")

ctypes.CDLL = forbidden
import computer_use_agent.cfstring_codec
import computer_use_agent.cfstring_ffi
import computer_use_agent.cfstring_refs
import computer_use_agent.cfstring_units
print("import-only-ok")
"""
    # Fixed interpreter and literal script; isolated installed import, no GUI.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.stdout == "import-only-ok\n"
    assert result.stderr == ""
