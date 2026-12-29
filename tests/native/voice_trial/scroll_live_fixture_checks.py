# Copyright 2026 Computer Use Agent contributors
"""Audit fixed build commands and compile a separate owned copy without UI."""

import importlib.util
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "tests/native/voice_trial"
FILES = (
    "ScrollLiveFixture.swift",
    "GeneralLiveFixtureConfig.swift",
    "scroll_live_build.py",
    "build-scroll-live-fixture.sh",
)
APP = Path("build/scroll-live-fixture/Scroll Live Fixture.app")
TIMEOUT = "scroll_fixture_check_timeout"
FAILED = "scroll_fixture_check_failed"


def _run(arguments: list[str], seconds: int) -> tuple[bytes, bytes]:
    process = subprocess.Popen(  # noqa: S603
        arguments,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        out, err = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate(timeout=5)
        raise AssertionError(TIMEOUT) from None
    if process.returncode:
        raise AssertionError(FAILED)
    return out, err


def main() -> None:
    """Keep every output in an owned temporary project; preserve prior bundles."""
    with tempfile.TemporaryDirectory(prefix="owned-scroll-fixture-") as temporary:
        root = Path(temporary)
        source = root / "tests/native/voice_trial"
        source.mkdir(parents=True)
        for name in FILES:
            data = (SOURCE / name).read_bytes()
            (source / name).write_bytes(data)
            assert (source / name).read_bytes() == data
        spec = importlib.util.spec_from_file_location(
            "scroll_fixture_build", source / "scroll_live_build.py"
        )
        assert spec is not None
        assert spec.loader is not None
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        commands: list[tuple[list[str], int]] = []
        with patch.object(
            builder,
            "_command",
            side_effect=lambda args, seconds: commands.append((args, seconds)),
        ):
            builder.build_fixture(root)
        executable = root / APP / "Contents/MacOS/SamanthaScrollLiveFixture"
        assert commands == [
            (
                [
                    "/usr/bin/swiftc",
                    "-warnings-as-errors",
                    "-module-cache-path",
                    str(root / "build/scroll-live-fixture/swift-cache"),
                    str(source / "GeneralLiveFixtureConfig.swift"),
                    str(source / "ScrollLiveFixture.swift"),
                    "-o",
                    str(executable),
                ],
                120,
            ),
            (
                [
                    "/usr/bin/codesign",
                    "--sign",
                    "-",
                    "--timestamp=none",
                    str(root / APP),
                ],
                15,
            ),
            (
                [
                    "/usr/bin/codesign",
                    "--verify",
                    "--deep",
                    "--strict",
                    str(root / APP),
                ],
                15,
            ),
        ]
        shutil.rmtree(root / APP)
        _run(["sh", "-n", str(source / "build-scroll-live-fixture.sh")], 15)
        out, err = _run(["sh", str(source / "build-scroll-live-fixture.sh")], 180)
        assert out == b""
        assert err == b""
        with (root / APP / "Contents/Info.plist").open("rb") as stream:
            info = plistlib.load(stream)
        assert (
            info["CFBundleIdentifier"] == "org.computer-use-agent.scroll-live-fixture"
        )
        assert info["CFBundleExecutable"] == "SamanthaScrollLiveFixture"
        assert info["CFBundlePackageType"] == "APPL"
        assert info["LSUIElement"] is False
        assert executable.is_file()
        assert not executable.is_symlink()
        _run(
            ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(root / APP)], 15
        )
        _, details = _run(
            ["/usr/bin/codesign", "--display", "--verbose=4", str(root / APP)], 15
        )
        assert b"Signature=adhoc" in details
        assert b"Authority=" not in details
        assert root / APP != ROOT / "build/Samantha Voice Trial.app"
    sys.stdout.write(
        "Scroll live fixture compile-only checks OK; live NOT_RUN; latency UNKNOWN\n"
    )


if __name__ == "__main__":
    main()
