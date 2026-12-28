# Copyright 2026 Computer Use Agent contributors
"""Build a separate ad hoc fixture bundle without executing it."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

COMPILER_SECONDS = 120
SIGN_SECONDS = 15
ARG_COUNT = 1
INVALID = "fixture_build_failed"


def _command(arguments: list[str], seconds: int) -> None:
    subprocess.run(  # noqa: S603
        arguments,
        check=True,
        timeout=seconds,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _build(output: Path) -> None:
    source = Path(__file__).resolve().parent
    output.mkdir(mode=0o700)
    try:
        executable = output / "Contents/MacOS/SamanthaGeneralLiveFixture"
        executable.parent.mkdir(parents=True)
        shutil.copyfile(
            source / "GeneralLiveFixture.plist", output / "Contents/Info.plist"
        )
        with tempfile.TemporaryDirectory(prefix="samantha-fixture-cache-") as cache:
            _command(
                [
                    "/usr/bin/swiftc",
                    "-warnings-as-errors",
                    "-module-cache-path",
                    cache,
                    str(source / "GeneralLiveFixtureConfig.swift"),
                    str(source / "GeneralLiveFixture.swift"),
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
        # The directory was exclusively created above; never clean older output.
        shutil.rmtree(output)
        raise


def _output(args: list[str]) -> Path:
    if len(args) != ARG_COUNT or Path(args[0]).suffix != ".app":
        raise ValueError(INVALID)
    return Path(args[0]).absolute()


def main(argv: list[str] | None = None) -> int:
    """Accept only a new app path, with fixed tool arguments and budgets."""
    args = sys.argv[1:] if argv is None else argv
    try:
        _build(_output(args))
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
        SystemExit,
    ):
        sys.stderr.write("fixture_build_failed\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
