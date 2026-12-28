// Copyright 2026 Computer Use Agent contributors
import Foundation

/// Local semantic and latency check. The full voice trial has a separate live gate.
@main
struct DraftModelChecks {
    @MainActor
    static func main() async {
        func inTime(_ elapsed: TimeInterval) -> Bool { elapsed >= 0 && elapsed < 30 }
        precondition(inTime(30.0.nextDown))
        precondition(!inTime(30) && !inTime(30.0.nextUp))
        precondition(!inTime(181.61)) // Historical first request from issue #99.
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
            if !exact || !inTime(elapsed) { failed = true }
        }
        if failed { exit(1) }
    }
}
