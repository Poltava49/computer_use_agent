# Copyright 2026 Computer Use Agent contributors

import ctypes
import json
import subprocess
import sys
from pathlib import Path

import pytest

from computer_use_agent.cfstring_ffi import CFIndex, CFRange, CFTypeID, UniChar

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin", reason="macOS CoreFoundation ABI"
)


def test_own_memory_native_cfstring_roundtrip(tmp_path: Path) -> None:
    script = """
import json
from computer_use_agent.cfstring_codec import load_native_codec
codec = load_native_codec()
values = ("", "\\x00A\\x00", "\\ufeff\\ufffe\\uffff", "e\\u0301🦊\\r\\n", "🦊" * 4096)
for value in values:
    owner = codec.encode_desired(value)
    try:
        with owner.borrow() as borrowed:
            assert codec.decode(borrowed) == value
    finally:
        owner.close()
    owner.close()
print(json.dumps({"own_memory_roundtrips": len(values), "success": True}))
"""
    # Fixed interpreter and synthetic CFStrings; no desktop or external inputs.
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert json.loads(result.stdout) == {"own_memory_roundtrips": 5, "success": True}
    assert result.stderr == ""


def test_cfstring_abi_matches_installed_apple_sdk(tmp_path: Path) -> None:
    source = Path(__file__).parents[1] / "fixtures" / "cfstring_abi_probe.c"
    executable = tmp_path / "cfstring-abi-probe"
    # Owned C fixture verifies public SDK signatures/layout, never calls AX/AppKit.
    build = subprocess.run(  # noqa: S603
        [
            "/usr/bin/xcrun",
            "--sdk",
            "macosx",
            "clang",
            "-std=c11",
            "-Werror",
            "-framework",
            "CoreFoundation",
            str(source),
            "-o",
            str(executable),
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.stderr == ""
    result = subprocess.run(  # noqa: S603
        [str(executable)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert json.loads(result.stdout) == {
        "index": ctypes.sizeof(CFIndex),
        "type_id": ctypes.sizeof(CFTypeID),
        "unit": ctypes.sizeof(UniChar),
        "pointer": ctypes.sizeof(ctypes.c_void_p),
        "range": ctypes.sizeof(CFRange),
        "range_align": ctypes.alignment(CFRange),
        "location": CFRange.location.offset,
        "length": CFRange.length.offset,
        "signed_index": 1,
        "unsigned_type": 1,
        "unsigned_unit": 1,
    }
    assert result.stderr == ""
