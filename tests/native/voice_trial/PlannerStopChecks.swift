import Foundation
import Darwin

@main
struct PlannerStopChecks {
    @MainActor
    static func main() async {
        let ready = Pipe()
        let planner = TrialPlanner(spawn: { process, _, output in
            process.executableURL = URL(fileURLWithPath: "/bin/sh")
            process.arguments = ["-c", "trap '' TERM; echo ready >&2; exec /bin/sleep 20"]
            process.standardOutput = output
            process.standardError = ready
            try process.run()
        })
        planner.start("test") { _ in fatalError("cancelled result") }
        let marker = ready.fileHandleForReading.availableData
        precondition(String(decoding: marker, as: UTF8.self) == "ready\n")
        let start = ProcessInfo.processInfo.systemUptime
        await withCheckedContinuation { done in
            planner.stop { done.resume() }
            precondition(planner.busy)
            planner.start("again") { precondition($0 == nil) }
        }
        precondition(!planner.busy)
        precondition(ProcessInfo.processInfo.systemUptime - start < 5)
    }
}
