# Copyright 2026 Computer Use Agent contributors
"""Build only the separate standard AppKit scroll fixture, never launch it."""

import os
import plistlib
import shutil
import signal
import subprocess
import sys
from pathlib import Path

COMPILER_SECONDS = 120
SIGN_SECONDS = 15
APP = Path("build/scroll-live-fixture/Scroll Live Fixture.app")
EXECUTABLE = "SamanthaScrollLiveFixture"
INVALID = "fixture_build_failed\n"


def _command(arguments: list[str], seconds: int) -> None:
    process = subprocess.Popen(  # noqa: S603
        arguments,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        code = process.wait(timeout=seconds)
    except (subprocess.TimeoutExpired, KeyboardInterrupt, SystemExit):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)
        raise
    if code:
        raise subprocess.CalledProcessError(code, arguments)


def build_fixture(root: Path) -> None:
    """Compile and sign only the fixed fixture bundle under an owned root."""
    source = root / "tests/native/voice_trial"
    output = root / APP
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir(mode=0o700)
    try:
        executable = output / "Contents/MacOS" / EXECUTABLE
        executable.parent.mkdir(parents=True)
        info = {
            "CFBundleExecutable": EXECUTABLE,
            "CFBundleIdentifier": "org.computer-use-agent.scroll-live-fixture",
            "CFBundleName": "Samantha Scroll Live Fixture",
            "CFBundlePackageType": "APPL",
            "CFBundleVersion": "1",
            "CFBundleShortVersionString": "0.1",
            "LSUIElement": False,
            "NSHighResolutionCapable": True,
        }
        with (output / "Contents/Info.plist").open("wb") as stream:
            plistlib.dump(info, stream)
        cache = output.parent / "swift-cache"
        cache.mkdir(exist_ok=True)
        _command(
            [
                "/usr/bin/swiftc",
                "-warnings-as-errors",
                "-module-cache-path",
                str(cache),
                str(source / "GeneralLiveFixtureConfig.swift"),
                str(source / "ScrollLiveFixture.swift"),
                "-o",
                str(executable),
            ],
            COMPILER_SECONDS,
        )
        _command(
            ["/usr/bin/codesign", "--sign", "-", "--timestamp=none", str(output)],
            SIGN_SECONDS,
        )
        _command(
            ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(output)],
            SIGN_SECONDS,
        )
    except (OSError, subprocess.SubprocessError, KeyboardInterrupt, SystemExit):
        # Only this exclusively created bundle is ours; existing output is preserved.
        shutil.rmtree(output)
        raise


def main(argv: list[str] | None = None) -> int:
    """Use a fixed owned output and reject all command-line overrides."""
    args = sys.argv[1:] if argv is None else argv
    if args:
        sys.stderr.write(INVALID)
        return 2
    try:
        build_fixture(Path(__file__).resolve().parents[3])
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
        SystemExit,
    ):
        sys.stderr.write(INVALID)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
