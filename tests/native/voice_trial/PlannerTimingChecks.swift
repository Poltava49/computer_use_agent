import Foundation
import Darwin

/// Only fixed phases and monotonic integer offsets may leave the process host.
private final class Samples: @unchecked Sendable {
    private let lock = NSLock()
    private var values: [(TrialPlanner.Phase, Int)] = []

    func append(_ phase: TrialPlanner.Phase, _ ms: Int) {
        lock.withLock { values.append((phase, ms)) }
    }

    func verify(_ phases: [TrialPlanner.Phase]) {
        let captured = lock.withLock { values }
        precondition(captured.map { $0.0 } == phases)
        let times = captured.map { $0.1 }
        precondition(times.first! >= 0 && times == times.sorted())
    }
}

@main
struct PlannerTimingChecks {
    @MainActor
    static func main() async {
        alarm(15)
        for content in [true, false] {
            let samples = Samples()
            let planner = TrialPlanner(draftSpawn: { process, prompt, output in
                let input = Pipe()
                process.standardInput = input
                process.standardOutput = output
                process.standardError = FileHandle.nullDevice
                process.executableURL = URL(fileURLWithPath: "/bin/sh")
                let finish = content ? #"printf '%s' '{"action":"clarify"}'"# : ""
                // Keep stdout whitespace-only until the input pipe reaches EOF.
                process.arguments = ["-c", #"printf ' \n\t\r'; cat >/dev/null; echo private >&2; "# + finish]
                try process.run()
                try input.fileHandleForWriting.write(contentsOf: Data(prompt.utf8))
                try input.fileHandleForWriting.close()
            }, measure: { samples.append($0, $1) })
            let answer: DraftPlan? = await withCheckedContinuation { done in
                planner.startDraft("private", baseline: "marker") { done.resume(returning: $0) }
            }
            precondition(answer == (content ? .clarify : nil))
            precondition(!planner.busy)
            if content {
                samples.verify([.queued, .spawned, .firstByte, .eof, .exited])
            } else {
                samples.verify([.queued, .spawned, .eof, .exited])
            }
        }
        alarm(0)
    }
}
