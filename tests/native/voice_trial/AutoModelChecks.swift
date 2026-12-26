import Foundation

@main
struct AutoModelChecks {
    @MainActor static func main() {
        Task { await run() }
        RunLoop.main.run()
    }

    @MainActor static func run() async {
        let planner = TrialPlanner()
        let cases: [(String, AutoPlan)] = [
            ("Открой приложение", .clarify),
            ("Не сворачивай Safari", .unsupported),
            ("Запусти браузер", .openSafari),
            ("Открой калькулятор", .openCalculator),
            ("Сверни Safari", .minimizeSafari),
            ("Убери калькулятор в док", .minimizeCalculator),
            ("Запиши в черновик слово вечер", .editDraft),
            ("Запусти браузер и сверни его", .unsupported)
        ]
        var failed = false
        for (index, item) in cases.enumerated() {
            alarm(30)
            let start = ProcessInfo.processInfo.systemUptime
            let result: AutoPlan? = await withCheckedContinuation { done in
                planner.startAuto(item.0) { done.resume(returning: $0) }
            }
            alarm(0)
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            let match = result == item.1
            print("case=\(index) match=\(match) actual=\(result?.rawValue ?? "none") seconds=\(elapsed)")
            if !match || elapsed >= 30 { failed = true }
        }
        exit(failed ? 1 : 0)
    }
}
