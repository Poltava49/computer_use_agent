# Copyright 2026 Computer Use Agent contributors
"""Exercise the actual final-result branch with isolated output ports."""

import re
import subprocess
import tempfile
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[3]
    cache = (root / "build/swift-cache").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    src = root / "native/voice_trial"
    source = (src / "TrialApp.swift").read_text(encoding="utf-8")
    branch = re.findall(
        r"(?ms)^        if final && usesPlanner \{.*?^        \}", source
    )
    assert len(branch) == 1
    helpers = re.findall(
        r"(?ms)^    private func (?:rejectRequest|clearFeedback|log)\(.*?^    \}",
        source,
    )
    events = (src / "TrialLog.swift").read_text(encoding="utf-8")
    event = re.findall(r"(?ms)^    enum Event: String \{.*?^    \}", events)
    assert len(event) == 1
    fixture = (
        """import Foundation
import OSLog
enum TrialLog {
"""
        + event[0]
        + """
    static var seen = [String]()
    static func record(_ event: Event, attempt: Int = 0, code: Int? = nil) {
        precondition(attempt == 7 && code == nil)
        seen.append(event.rawValue)
    }
}
final class Label { var stringValue = ""; var isHidden = true }
final class Planner {
    func start(_ request: String, completion: (TrialPlan?) -> Void) { fatalError() }
}
@MainActor final class Trial {
    struct Launch { let generation = 7 }
    struct Speech { func responseMilliseconds() -> Int? { nil } }
    let speech = Speech()
    let launch = Launch()
    let planner = Planner()
    let heard = Label(), status = Label()
    var feedback = TrialFeedback()
    enum BrowserMode { case active, local }
    var browserTrial = BrowserMode.local
    var browserAction: Bool?
    func authorizeBrowserDocument(_ request: String, generation: Int) { fatalError() }
    func planBrowser(_ request: String, generation: Int) { fatalError() }
    var usesWindow = false, usesDraft = false, usesAuto = false
    var ended = false
    func finish(_ message: String) { ended = true }
    func active(_ expected: Int) -> Bool { true }
    func present(_ plan: TrialPlan?, generation: Int) { fatalError() }
    func planAuto(_ request: String, generation: Int) { fatalError() }
    func planWindow(_ request: String, generation: Int) { fatalError() }
    func planDraft(_ request: String, generation: Int) { fatalError() }
"""
        + "\n".join(helpers)
        + """
    func probe(_ text: String, final: Bool, usesPlanner: Bool) {
        let expected = 7
"""
        + branch[0]
        + """
    }
}
@MainActor func check() -> Bool {
    var ok = true
    for mode in 1...6 {
        for (text, reason) in [("Сверни Safari", "wrong_wake"),
                               ("Самантаже", "wrong_wake"),
                               ("Саманта", "missing_request"),
                               ("Саманта,", "missing_request"),
                               ("Саманта.", "missing_request"),
                               ("Саманта, ...", "missing_request")] {
            TrialLog.seen = []
            let trial = Trial()
            trial.browserAction = mode >= 5 ? true : nil
            if mode == 6 { trial.browserTrial = .active }
            trial.usesAuto = mode == 4
            trial.usesWindow = mode == 3
            trial.usesDraft = mode == 2
            trial.probe(text, final: true, usesPlanner: true)
            let event = TrialLog.seen == [reason]
            let preview = !trial.heard.isHidden &&
                trial.heard.stringValue.contains(text)
            if !event || !preview || !trial.ended {
                print("mode", mode, "expected", reason,
                      "event", event, "preview", preview)
                ok = false
            }
        }
    }
    precondition(TrialPlan.request("Саманта. сверни Safari") == "сверни Safari")
    precondition(TrialPlan.request("Саманта: сверни Safari") == "сверни Safari")
    return ok
}
MainActor.assumeIsolated { exit(check() ? 0 : 1) }
"""
    )
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "main.swift"
        file.write_text(fixture, encoding="utf-8")
        binary = file.with_suffix("")
        subprocess.run(  # noqa: S603
            [
                "/usr/bin/swiftc",
                "-warnings-as-errors",
                "-module-cache-path",
                str(cache),
                str(file),
                str(src / "TrialPlan.swift"),
                str(src / "TrialFeedback.swift"),
                "-o",
                str(binary),
            ],
            check=True,
            timeout=60,
        )
        return subprocess.run([binary], check=False, timeout=10).returncode  # noqa: S603


if __name__ == "__main__":
    raise SystemExit(main())
