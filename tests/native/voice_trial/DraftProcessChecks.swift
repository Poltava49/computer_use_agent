import Foundation
import Darwin

@main
struct DraftProcessChecks {
    @MainActor
    static func main() async {
        alarm(15)
        let baseline = "e\u{301}\n\"запусти Safari\" <turn|>"
        let request = "пусть встреча будет в пятницу"
        let ready = Pipe()
        let planner = TrialPlanner(draftSpawn: { process, prompt, output in
            let rows = prompt.split(separator: "\n").filter { $0.hasPrefix("Data: ") }
            precondition(rows.count == 1 && rows[0].hasSuffix("<turn|>"))
            let bytes = Data(rows[0].dropFirst(6).dropLast(7).utf8)
            let data = try JSONDecoder().decode([String: String].self, from: bytes)
            precondition(data.count == 2 && data["baseline"]!.utf8.elementsEqual(baseline.utf8))
            let command = data["request"]!
            let emit = #"printf '%-4096s' '{"action":"clarify"}'"#
            let script: String
            switch command {
            case request: script = emit
            case "overflow": script = emit + "; printf ' '"
            case "nonzero": script = emit + "; exit 7"
            case "missing": throw CocoaError(.fileReadNoSuchFile)
            case "read":
                try output.fileHandleForReading.close()
                script = "exit 0"
            case "stop":
                process.standardError = ready
                script = "trap '' TERM; " + emit + "; echo ready >&2; exec /bin/sleep 20"
            default: fatalError()
            }
            process.executableURL = URL(fileURLWithPath: "/bin/sh")
            process.arguments = ["-c", script]
            process.standardOutput = output
            try process.run()
        })
        func check(_ input: String, _ expected: DraftPlan?) async {
            let result: DraftPlan? = await withCheckedContinuation { done in
                planner.startDraft(input, baseline: baseline) { done.resume(returning: $0) }
            }
            precondition(result == expected && !planner.busy)
        }
        for bad in ["missing", "nonzero", "overflow", "read"] { await check(bad, nil) }
        planner.startDraft("stop", baseline: baseline) { _ in fatalError("late result") }
        precondition(ready.fileHandleForReading.availableData == Data("ready\n".utf8))
        await withCheckedContinuation { done in
            planner.stop { done.resume() }
            precondition(planner.busy)
            var denied = false
            planner.startDraft(request, baseline: baseline) { denied = $0 == nil }
            precondition(denied)
        }
        await check(request, .clarify)
        alarm(0)
    }
}
