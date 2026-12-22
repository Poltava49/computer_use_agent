# Copyright 2026 Computer Use Agent contributors
"""Bounded public CoreGraphics discovery without a window server."""

import ctypes
from typing import cast

import pytest

import computer_use_agent.window_discovery as module
from computer_use_agent.window_contracts import WindowReadError

_ARRAY = 10


class Fake(module._Libraries):  # noqa: SLF001 -- public ABI boundary double.
    def __init__(self) -> None:
        self._keys = {"pid": 11, "name": 12, "layer": 13}
        self.rows: list[int] = [100]
        self.dictionary: dict[int, dict[int, int]] = {100: {11: 42, 12: 43, 13: 44}}
        self.values: dict[int, object] = {42: 123, 43: "Test\x1b[31m", 44: 0}
        self.released: list[int] = []
        self.calls: list[str] = []
        self.wrong = ""

    def call(self, name: str, *args: object) -> int:  # noqa: C901, PLR0911 -- Exhaustive fake public CF/CG dispatch.
        self.calls.append(name)
        ref = cast("int", args[0]) if args else 0
        types = {
            "CFArrayGetTypeID": 1,
            "CFDictionaryGetTypeID": 2,
            "CFNumberGetTypeID": 3,
            "CFStringGetTypeID": 4,
        }
        if name in types:
            return types[name]
        if name == "CGWindowListCopyWindowInfo":
            assert args == (0x11, 0)
            return 10
        if name == "CFGetTypeID":
            if self.wrong == "array" and ref == _ARRAY:
                return 0
            return (
                1
                if ref == _ARRAY
                else 2
                if ref in self.dictionary
                else 4
                if isinstance(self.values.get(ref), str)
                else 3
            )
        if name == "CFArrayGetCount":
            return len(self.rows)
        if name == "CFArrayGetValueAtIndex":
            return self.rows[cast("int", args[1])]
        if name == "CFDictionaryGetValue":
            return self.dictionary[ref].get(cast("int", args[1]), 0)
        if name == "CFNumberIsFloatType":
            return int(type(self.values[ref]) is not int)
        if name == "CFNumberGetValue":
            ctypes.cast(
                cast("ctypes.c_void_p", args[2]), ctypes.POINTER(ctypes.c_int32)
            ).contents.value = cast("int", self.values[ref])
            return int(self.wrong != "conversion")
        if name == "CFStringGetLength":
            return len(cast("str", self.values[ref]).encode("utf-16-le")) // 2
        if name == "CFStringGetCharacters":
            value = cast("str", self.values[ref]).encode("utf-16-le")
            length = cast("module._Range", args[1]).length  # noqa: SLF001 -- inspect ABI value.
            ctypes.memmove(cast("ctypes.c_void_p", args[2]), value, length * 2)
            return 0
        if name == "CFRelease":
            self.released.append(ref)
            return 0
        raise AssertionError(name)


def test_discovery_uses_metadata_only_and_releases_array() -> None:
    fake = Fake()
    result = fake.applications()
    assert [(app.pid, app.label) for app in result] == [(123, "Test\x1b[31m")]
    assert fake.released == [10]
    assert not any("Image" in name for name in fake.calls)
    assert fake._keys == {"pid": 11, "name": 12, "layer": 13}  # noqa: SLF001 -- ensure no window-name lookup.


@pytest.mark.parametrize(
    "mode", ["array", "conversion", "overflow", "bad_pid", "float", "bad_name"]
)
def test_malformed_metadata_fails_without_partial_result(mode: str) -> None:
    fake = Fake()
    if mode in {"array", "conversion"}:
        fake.wrong = mode
    elif mode == "overflow":
        fake.rows *= 257
    elif mode == "bad_pid":
        fake.values[42] = 0
    elif mode == "float":
        fake.values[42] = 1.5
    else:
        fake.values[43] = 123
    with pytest.raises(WindowReadError):
        fake.applications()
    assert fake.released == [10]


def test_duplicate_pid_layers_missing_name_and_own_pid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = Fake()
    fake.rows *= 2
    fake.dictionary[100].pop(12)
    assert fake.applications()[0].label == "Application"
    fake.values[44] = 2
    assert fake.applications() == ()
    fake.values[44] = 0
    monkeypatch.setattr("computer_use_agent.window_discovery.os.getpid", lambda: 123)
    assert fake.applications() == ()


def test_text_bounds_utf16_and_empty() -> None:
    fake = Fake()
    fake.values[43] = "a" * 63 + "😀"
    assert fake.text(43) == "a" * 63 + "�"
    fake.values[43] = ""
    assert fake.text(43) == ""


def test_application_limit_and_duplicate_deduplication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("computer_use_agent.window_discovery.os.getpid", lambda: 99999)
    fake = Fake()
    fake.rows *= 32
    assert len(fake.applications()) == 1
    fake.rows = list(range(100, 133))
    for index, row in enumerate(fake.rows):
        pid_ref = 1000 + index
        fake.dictionary[row] = {11: pid_ref, 13: 44}
        fake.values[pid_ref] = 1000 + index
    with pytest.raises(WindowReadError):
        fake.applications()
    assert fake.released == [10, 10]


def test_copied_array_release_error_is_not_success() -> None:
    class Broken(Fake):
        def call(self, name: str, *args: object) -> int:
            if name == "CFRelease":
                message = "release_failed"
                raise OSError(message)
            return super().call(name, *args)

    with pytest.raises(OSError, match="release_failed"):
        Broken().applications()


class Function:
    def __init__(self) -> None:
        self.argtypes: object = None
        self.restype: object = None

    def __call__(self, *_args: object) -> int:
        return 0


class Library:
    def __init__(self) -> None:
        self.functions: dict[str, Function] = {}

    def __getattr__(self, name: str) -> Function:
        return self.functions.setdefault(name, Function())


def test_public_ffi_abi_declarations(monkeypatch: pytest.MonkeyPatch) -> None:
    cf, cg = Library(), Library()

    def initialize(self: module._Libraries) -> None:
        self.cf = cast("ctypes.CDLL", cf)

    def symbol(_library: object, name: str) -> ctypes.c_void_p:
        symbols = {
            "kCGWindowOwnerPID": 11,
            "kCGWindowOwnerName": 12,
            "kCGWindowLayer": 13,
        }
        return ctypes.c_void_p(symbols[name])

    monkeypatch.setattr(
        "computer_use_agent.window_discovery._WindowLibraries.__init__", initialize
    )
    monkeypatch.setattr(
        "computer_use_agent.window_discovery.ctypes.CDLL", lambda _path: cg
    )
    monkeypatch.setattr(ctypes.c_void_p, "in_dll", symbol)
    monkeypatch.setattr("computer_use_agent.window_discovery.sys.platform", "darwin")
    native = module._Libraries()  # noqa: SLF001 -- public declarations are private implementation.
    pointer = ctypes.c_void_p
    assert cg.CGWindowListCopyWindowInfo.argtypes == [ctypes.c_uint32, ctypes.c_uint32]
    assert cg.CGWindowListCopyWindowInfo.restype is pointer
    assert cf.CFDictionaryGetValue.argtypes == [pointer, pointer]
    assert cf.CFDictionaryGetValue.restype is pointer
    assert cf.CFNumberGetValue.argtypes == [pointer, ctypes.c_long, pointer]
    assert cf.CFNumberGetValue.restype is ctypes.c_ubyte
    assert cf.CFStringGetCharacters.argtypes == [pointer, module._Range, pointer]  # noqa: SLF001 -- verify by-value CFRange.
    assert cf.CFStringGetCharacters.restype is None
    assert native.call("CGWindowListCopyWindowInfo", 0x11, 0) == 0
