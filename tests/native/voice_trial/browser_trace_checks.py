# Copyright 2026 Computer Use Agent contributors
"""Compile only the recorder, without model or application dependencies."""

import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BOUND = 8192
RECORDS = 128


def run(
    arguments: list[str], *, timeout: int = 30
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # noqa: S603
        arguments,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def main() -> None:
    source = (ROOT / "tests/native/voice_trial/BrowserModelChecks.swift").read_text()
    recorder, separator, _ = source.partition("// Synthetic inputs only.")
    assert separator
    with tempfile.TemporaryDirectory(prefix="recorder own ") as temporary:
        folder = Path(temporary)
        swift = folder / "main.swift"
        swift.write_text(
            recorder + "\nfor _ in 0..<140 { "
            "BrowserCheckTrace.shared.record(.provider_mapping, .begin) }\n"
        )
        binary = folder / "recorder"
        cache = ROOT / "build/swift-cache"
        cache.mkdir(parents=True, exist_ok=True)
        compiled = run(
            [
                "/usr/bin/swiftc",
                "-warnings-as-errors",
                "-module-cache-path",
                str(cache),
                str(swift),
                "-o",
                str(binary),
            ],
            timeout=120,
        )
        assert compiled.returncode == 0, compiled.stderr
        trace = folder / "trace"
        for arguments in [
            [],
            ["page", "wrong", str(trace)],
            ["page", "--phase-trace", str(trace), "extra"],
        ]:
            result = run([str(binary), *arguments])
            assert result.returncode == 0
            assert result.stdout == result.stderr == b""
            assert not trace.exists()
        result = run([str(binary), "page", "--phase-trace", str(trace)])
        assert result.returncode == 0
        assert result.stdout == result.stderr == b""
        assert trace.read_bytes() == b"provider_mapping:begin\n" * RECORDS
        trace.write_bytes(b"x" * BOUND)
        result = run([str(binary), "page", "--phase-trace", str(trace)])
        assert result.returncode == 0
        assert trace.read_bytes() == b"x" * BOUND
        assert set(result.stderr.splitlines()) == {b"trace=unavailable"}
        trace.unlink()
        sibling = folder / "sibling"
        sibling.write_bytes(b"keep")
        trace.symlink_to(sibling)
        result = run([str(binary), "page", "--phase-trace", str(trace)])
        assert sibling.read_bytes() == b"keep"
        assert set(result.stderr.splitlines()) == {b"trace=unavailable"}
        trace.unlink()
        trace.mkdir()
        result = run([str(binary), "page", "--phase-trace", str(trace)])
        assert set(result.stderr.splitlines()) == {b"trace=unavailable"}


if __name__ == "__main__":
    main()
