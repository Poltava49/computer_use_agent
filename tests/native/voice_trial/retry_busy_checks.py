# Copyright 2026 Computer Use Agent contributors
"""Compile the production start gate with isolated dependencies."""

import re
import subprocess
import tempfile
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[3]
    cache = (root / "build/swift-cache").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    source = (root / "native/voice_trial/TrialApp.swift").read_text(encoding="utf-8")
    matches = re.findall(r"(?ms)^    private var canStart: Bool \{.*?^    \}", source)
    assert len(matches) == 1
    fixture = (
        """import Foundation
struct Gate {
    let launch = (deadline: Optional<Double>.none, locked: false)
    struct Planner { let busy = false }
    struct Speech { let retryBusy: Bool }
    let windowAction = Planner()
    enum Mode { case off, invalid }
    struct Browser { let busy: Bool, locked: Bool }
    let browserTrial = Mode.off
    let browserAction: Browser? = nil
    let planner = Planner()
    let speech: Speech
    struct Consent { let busy: Bool }
    var browserDocumentConsent: Consent? = nil
    let classifier: Process? = nil
    let draftLocked = false
"""
        + matches[0]
        + """
    func probe() -> Bool { canStart }
}
let idle = Gate(speech: .init(retryBusy: false)).probe()
let busy = Gate(speech: .init(retryBusy: true)).probe()
print("idle canStart=\\(idle) expected=true")
print("retryBusy canStart=\\(busy) expected=false")
let ready = Gate(speech: .init(retryBusy: false),
                 browserDocumentConsent: .init(busy: false)).probe()
let consenting = Gate(speech: .init(retryBusy: false),
                      browserDocumentConsent: .init(busy: true)).probe()
print("consentIdle canStart=\\(ready) expected=true")
print("consentBusy canStart=\\(consenting) expected=false")
exit(idle && !busy && ready && !consenting ? 0 : 1)
"""
    )
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "main.swift"
        file.write_text(fixture, encoding="utf-8")
        binary = file.with_suffix("")
        # Fixed compiler and arguments, no shell or user input.
        subprocess.run(  # noqa: S603
            [
                "/usr/bin/swiftc",
                "-warnings-as-errors",
                "-module-cache-path",
                str(cache),
                str(file),
                "-o",
                str(binary),
            ],
            check=True,
            timeout=60,
        )
        # Only run the binary just built inside the private temporary directory.
        return subprocess.run([binary], check=False, timeout=10).returncode  # noqa: S603


if __name__ == "__main__":
    raise SystemExit(main())
