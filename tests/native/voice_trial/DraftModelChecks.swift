// Copyright 2026 Computer Use Agent contributors
import Foundation

/// Optional semantic check only. No microphone, UI or trial deadline.
@main
struct DraftModelChecks {
    @MainActor
    static func main() async {
        let planner = TrialPlanner()
        let requests = [
            "перенеси встречу на пятницу",
            "пусть встреча будет в пятницу",
            "открой Safari",
        ]
        var failed = false
        for (index, request) in requests.enumerated() {
            let start = ProcessInfo.processInfo.systemUptime
            let result: DraftPlan? = await withCheckedContinuation { done in
                planner.startDraft(request, baseline: "Встреча в среду") {
                    done.resume(returning: $0)
                }
            }
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            let expected: DraftPlan = index == 2 ? .unsupported : .replaceText("Встреча в пятницу")
            let exact = result == expected
            print("case=\(index) exact=\(exact) valid=\(result != nil) seconds=\(elapsed)")
            if !exact { failed = true }
        }
        if failed { exit(1) }
    }
}
