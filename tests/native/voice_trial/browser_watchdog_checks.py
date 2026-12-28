# Copyright 2026 Computer Use Agent contributors
"""Exercise only synthetic watchdog diagnostics and shell status boundaries."""

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DIRECTORY = ROOT / "tests/native/voice_trial"
REPORTER = DIRECTORY / "browser_press_diagnostics.py"
HELPER = DIRECTORY / "browser_press_run.sh"
LABEL = "provider_mapping"
BYTE_BOUND = 8192
CLI_ERROR = 2
HEADER = "BrowserPressChecks failure status=7\n"


def command(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Bound every own synthetic command without running application code."""
    return subprocess.run(  # noqa: S603
        arguments,
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )


def reporter(trace: Path, status: str = "7") -> subprocess.CompletedProcess[str]:
    return command([sys.executable, str(REPORTER), str(trace), status])


def expect(result: subprocess.CompletedProcess[str], code: int, stderr: str) -> None:
    assert result.returncode == code, (result.returncode, result.stderr)
    assert result.stdout == ""
    assert result.stderr == stderr, result.stderr


def trace_checks(folder: Path) -> None:
    trace = folder / "PRIVATE trace"
    expect(reporter(trace), 0, HEADER + "trace=missing\n")
    cases = [
        (b"", "trace=empty\n"),
        (
            b"provider_mapping:begin\nprovider_mapping:end\n",
            "phase=provider_mapping:begin\nphase=provider_mapping:end\n",
        ),
        (b"provider_mapping:begin\n", "phase=provider_mapping:begin\n"),
        (
            b"provider_mapping:begin\nPRIVATE",
            "phase=provider_mapping:begin\ntrace=partial\n",
        ),
        (b"PRIVATE\nprovider_mapping:end\n", "trace=invalid\n"),
        (b"provider_mapping:begin extra\n", "trace=invalid\n"),
        (b"provider_mapping:wrong\n", "trace=invalid\n"),
        (b"\xff\n", "trace=invalid\n"),
        (b"x" * 8192, "trace=partial\n"),
        (b"x" * 8193, "trace=oversize\n"),
        (b"provider_mapping:begin\n" * 128, "phase=provider_mapping:begin\n" * 128),
        (b"provider_mapping:begin\n" * 129, "trace=oversize\n"),
    ]
    for data, expected in cases:
        trace.write_bytes(data)
        result = reporter(trace)
        expect(result, 0, HEADER + expected)
        assert len(result.stderr.encode()) <= BYTE_BOUND
        expect(reporter(trace, "0"), 0, "")
    trace.unlink()
    trace.mkdir()
    expect(reporter(trace), 0, HEADER + "trace=unavailable\n")
    for invalid in ["-1", "256", "PRIVATE", "1.5"]:
        result = reporter(trace, invalid)
        assert result.returncode == CLI_ERROR
        assert "PRIVATE" not in result.stdout + result.stderr
    result = command([sys.executable, str(REPORTER)])
    assert result.returncode == CLI_ERROR


def shell_checks(folder: Path) -> None:
    harness = folder / "harness.sh"
    harness.write_text("""#!/bin/sh
set -eu
. "$1"
tmp=$2
reporter=$3
scenario=$4
mkdir "$tmp"
trap 'rm -rf "$tmp"' EXIT
printf '%s\\n' provider_mapping:begin > "$tmp/phases"
case "${5-valid}" in
 missing) rm "$tmp/phases" ;;
 invalid) printf 'PRIVATE\\n' > "$tmp/phases" ;;
 oversize) dd if=/dev/zero of="$tmp/phases" bs=8193 count=1 2>/dev/null ;;
esac
case "$scenario" in
 success) code='printf "BrowserPressChecks OK\\n"' ;;
 seven) code='printf RAW_PRIVATE; printf RAW_SECRET >&2; exit 7' ;;
 signal) code='kill -ALRM $$' ;;
esac
if browser_press_run "$tmp" "$reporter" /bin/sh -c "$code"; then
 cat "$tmp/stdout"
else
 status=$?
 exit "$status"
fi
""")
    sibling = folder / "sibling"
    sibling.write_text("keep")
    for scenario, status in [("success", 0), ("seven", 7), ("signal", 142)]:
        own = folder / ("own " + scenario)
        result = command(
            ["/bin/sh", str(harness), str(HELPER), str(own), str(REPORTER), scenario]
        )
        assert result.returncode == status, (scenario, result)
        assert not own.exists()
        assert sibling.read_text() == "keep"
        assert "RAW_" not in result.stdout + result.stderr
        if status == 0:
            assert result.stdout == "BrowserPressChecks OK\n"
            assert result.stderr == ""
        else:
            assert result.stdout == ""
            assert f"BrowserPressChecks failure status={status}\n" in result.stderr
    for trace_mode in ["missing", "invalid", "oversize"]:
        for scenario, status in [("seven", 7), ("signal", 142)]:
            own = folder / (trace_mode + scenario)
            result = command(
                [
                    "/bin/sh",
                    str(harness),
                    str(HELPER),
                    str(own),
                    str(REPORTER),
                    scenario,
                    trace_mode,
                ]
            )
            assert result.returncode == status
            assert result.stdout == ""
            assert result.stderr == (
                f"BrowserPressChecks failure status={status}\ntrace={trace_mode}\n"
            ), (scenario, trace_mode, result.stderr)
            assert not own.exists()
            assert sibling.read_text() == "keep"
    broken = folder / "broken.py"
    broken.write_text(
        'import sys\nprint("PRIVATE_REPORTER", file=sys.stderr)\nsys.exit(2)\n'
    )
    for scenario, status in [("seven", 7), ("signal", 142), ("success", 0)]:
        own = folder / ("broken " + scenario)
        result = command(
            ["/bin/sh", str(harness), str(HELPER), str(own), str(broken), scenario]
        )
        assert result.returncode == status
        assert "PRIVATE_REPORTER" not in result.stdout + result.stderr
        assert not own.exists()
        if status:
            assert "reporter=failed\n" in result.stderr
        else:
            assert result.stderr == ""


def main() -> None:
    assert REPORTER.is_file(), "diagnostic reporter missing"
    assert HELPER.is_file(), "diagnostic shell helper missing"
    with tempfile.TemporaryDirectory(prefix="watchdog own ") as temporary:
        folder = Path(temporary)
        trace_checks(folder)
        shell_checks(folder)
    sys.stdout.write("Browser watchdog synthetic checks OK\n")


if __name__ == "__main__":
    main()
