# Copyright 2026 Computer Use Agent contributors

"""Exercise the installed codec with fake CF ownership and closed output."""

from __future__ import annotations

import json
import sys
import traceback
from dataclasses import dataclass
from typing import TYPE_CHECKING

from computer_use_agent.cfstring_codec import CFStringCodec
from computer_use_agent.cfstring_units import CFStringCodecError

if TYPE_CHECKING:
    import ctypes
    from collections.abc import Callable

_LIMIT_UNITS = 131073
_DESIRED_OVERFLOW = 4097
_MARKER = "CFSTRING_PRIVATE_SENTINEL"


@dataclass
class Record:
    """Keep synthetic contents and reference counts within this process."""

    units: tuple[int, ...]
    references: int = 1
    kind: int = 7


class FakeAPI:
    """Model immutable Copy aliasing as an additional independent ownership."""

    def __init__(self) -> None:
        self.records: dict[int, Record] = {}
        self.creates = self.copies = self.releases = self.characters_calls = 0
        self.length_override: int | None = None

    def string_type_id(self) -> int:
        return 7

    def type_id(self, reference: int) -> int:
        return self.records[reference].kind

    def create(self, units: tuple[int, ...]) -> int:
        self.creates += 1
        reference = 100 + self.creates
        self.records[reference] = Record(units)
        return reference

    def copy(self, reference: int) -> int:
        self.copies += 1
        self.records[reference].references += 1
        return reference

    def length(self, reference: int) -> int:
        if self.length_override is not None:
            return self.length_override
        return len(self.records[reference].units)

    def characters(
        self,
        reference: int,
        length: int,
        buffer: ctypes.Array[ctypes.c_ushort],
    ) -> None:
        self.characters_calls += 1
        units = self.records[reference].units
        assert len(units) == length
        for index, unit in enumerate(units):
            buffer[index] = unit

    def release(self, reference: int) -> None:
        self.releases += 1
        self.records[reference].references -= 1
        assert self.records[reference].references >= 0


def expect_error(action: Callable[[], object], reason: str) -> None:
    captured: CFStringCodecError | None = None
    try:
        action()
    except CFStringCodecError as error:
        captured = error
    assert captured is not None
    assert captured.reason == reason
    assert str(captured) == "CFString codec error"
    assert _MARKER not in repr(captured)
    assert _MARKER not in "".join(traceback.format_exception(captured))


def exercise() -> dict[str, object]:
    api = FakeAPI()
    codec = CFStringCodec(api)
    samples = ("", "\x00A\x00", "\ufeffe\u0301🦊\r\n\ufffe\uffff")
    for text in samples:
        owner = codec.encode_desired(text)
        try:
            with owner.borrow() as borrowed:
                assert codec.decode(borrowed) == text
                # The aliased snapshot released its +1, not the source ownership.
                assert sum(item.references for item in api.records.values()) == 1
        finally:
            owner.close()
        owner.close()
    assert all(item.references == 0 for item in api.records.values())

    overflow = "x" * _DESIRED_OVERFLOW
    creates = api.creates
    expect_error(lambda: codec.encode_desired(overflow), "limit")
    malformed = _MARKER + "\ud800"
    expect_error(lambda: codec.encode_desired(malformed), "invalid_unicode")
    assert api.creates == creates

    owner = codec.encode_desired("synthetic bound input")
    api.length_override = _LIMIT_UNITS
    characters_before = api.characters_calls
    try:
        with owner.borrow() as borrowed:
            expect_error(lambda: codec.decode(borrowed), "limit")
        assert api.characters_calls == characters_before
    finally:
        api.length_override = None
        owner.close()

    owner = codec.encode_desired("synthetic wrong type")
    copies_before = api.copies
    api.records[100 + api.creates].kind = 8
    try:
        with owner.borrow() as borrowed:
            expect_error(lambda: codec.decode(borrowed), "wrong_type")
        expect_error(lambda: codec.decode(borrowed), "invalid_reference")
        assert api.copies == copies_before
    finally:
        owner.close()
    assert all(item.references == 0 for item in api.records.values())
    return {
        "status": "passed",
        "roundtrips": len(samples),
        "bound_refusals": 2,
        "safe_errors": 5,
        "creates": api.creates,
        "copies": api.copies,
        "releases": api.releases,
        "characters_calls": api.characters_calls,
        "ownership_balanced": True,
    }


if __name__ == "__main__":
    try:
        sys.stdout.write(json.dumps(exercise()))
    except Exception:  # noqa: BLE001
        # A failed owned fixture must not print synthetic contents or FFI refs.
        sys.stderr.write("cfstring_codec_fixture_failed\n")
        raise SystemExit(1) from None
