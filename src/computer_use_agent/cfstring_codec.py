# Copyright 2026 Computer Use Agent contributors

"""Exact CFString conversion without desktop access or client-supplied pointers."""

from computer_use_agent.cfstring_ffi import CFStringAPI, UniChar, load_native_api
from computer_use_agent.cfstring_refs import BorrowedCFRef, OwnedCFString, _Backend
from computer_use_agent.cfstring_units import (
    MAX_READ_UNITS,
    closed,
    decode_units,
    encode_desired_units,
    fail,
)


class CFStringCodec:
    """A codec bound to one trusted API and its ownership provenance."""

    def __init__(self, api: CFStringAPI) -> None:
        """Keep the injected backend separate from all other codec instances."""
        self._backend = _Backend(api)

    def __repr__(self) -> str:
        """Exclude private backend, refs and text."""
        return "CFStringCodec()"

    def encode_desired(self, value: str) -> OwnedCFString:
        """Validate desired text before native calls and transfer one owned ref."""
        return closed(lambda: self._encode(value))

    def _encode(self, value: str) -> OwnedCFString:
        units = encode_desired_units(value)
        owner = self._backend.create(units)
        accepted = False
        try:
            with owner.borrow() as view:
                self._backend.check(view)
            accepted = True
            return owner
        finally:
            if not accepted:
                owner.close()

    def decode(self, source: BorrowedCFRef) -> str:
        """Decode an immutable temporary snapshot, never the mutable source."""
        return closed(lambda: self._decode(source))

    def _decode(self, source: BorrowedCFRef) -> str:
        snapshot = self._backend.copy(source)
        try:
            with snapshot.borrow() as view:
                self._backend.check(view)
                length = self._backend.length(view)
                if type(length) is not int:
                    fail("invalid_input")
                if not 0 <= length <= MAX_READ_UNITS:
                    fail("limit")
                if length == 0:
                    return ""
                buffer = (UniChar * length)()
                self._backend.characters(view, length, buffer)
                return decode_units(tuple(buffer))
        finally:
            snapshot.close()


def load_native_codec() -> CFStringCodec:
    """Explicitly construct the macOS binding; import alone never loads it."""
    return CFStringCodec(load_native_api())
