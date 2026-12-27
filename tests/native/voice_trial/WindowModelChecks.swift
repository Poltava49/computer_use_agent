import Foundation

@main
struct WindowModelChecks {
    @MainActor static func main() async {
        let planner = TrialPlanner()
        let cases: [(String, WindowPlan)] = [
            ("сверни калькулятор", .calculator),
            ("убери окно браузера в док", .safari),
            ("не сворачивай Safari", .unsupported)
        ]
        var failed = false
        for (index, item) in cases.enumerated() {
            let start = ProcessInfo.processInfo.systemUptime
            let result: WindowPlan? = await withCheckedContinuation { done in
                planner.startWindow(item.0) { done.resume(returning: $0) }
            }
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            let match = result == item.1
            print("case=\(index) match=\(match) seconds=\(elapsed)")
            if !match || elapsed >= 30 { failed = true }
        }
        if failed { exit(1) }
    }
}
