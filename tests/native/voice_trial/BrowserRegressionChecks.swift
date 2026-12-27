import Foundation
import Darwin

// Only this test executable shadows the unqualified uptime source used by the planner.
final class ProcessInfo: @unchecked Sendable {
    static let processInfo = ProcessInfo()
    private let lock = NSLock()
    private var time: TimeInterval = 0
    var systemUptime: TimeInterval { lock.withLock { time } }
    func set(_ value: TimeInterval) { lock.withLock { time = value } }
}

private let entered = DispatchSemaphore(value: 0)
private let release = DispatchSemaphore(value: 0)

func fast_load(_ path: String) -> Bool { true }
func fast_label(_ json: String) -> Int32 { fatalError("unexpected classifier") }
func fast_browser(_ prompt: String, _ grammar: String) -> Int32 {
    entered.signal()
    release.wait()
    return 65
}

@main @MainActor
struct BrowserRegressionChecks {
    static func main() {
        alarm(30)
        Task {
            let item = BrowserTarget(ref: UUID().uuidString, name: "Fixture", expanded: false)!
            let snapshot = BrowserObservation(snapshotID: UUID().uuidString, targets: [item])!
            let input = BrowserPrompt("Открой раздел", snapshot)!
            let ok: Bool
            if FastResponse.enabled {
                ok = await foreignStop(input, item.ref)
            } else {
                ok = await deadline(input, item.ref)
            }
            exit(ok ? 0 : 1)
        }
        // Keep Foundation's Process termination notifications serviced.
        RunLoop.main.run()
    }

    private static func deadline(_ input: BrowserPrompt, _ ref: String) async -> Bool {
        let clock = ProcessInfo.processInfo
        var passed = true
        for time in [0.999, 1.0, 1.001] {
            clock.set(0)
            let planner = TrialPlanner(measure: { phase, _ in
                if phase == .exited { clock.set(time) }
            })
            var malformed = 0
            let raw: Data? = await withCheckedContinuation { done in
                planner.startBrowserProvider(input, deadline: 1, spawn: { process, _, pipe in
                    process.executableURL = URL(fileURLWithPath: "/usr/bin/printf")
                    process.arguments = ["A"]
                    process.standardOutput = pipe
                    try process.run()
                }, onMalformed: { malformed += 1 }) { done.resume(returning: $0) }
            }
            precondition(clock.systemUptime == time && !planner.busy && malformed == 0)
            let press = input.parse(raw) == .press(ref)
            let ok = time < 1 ? press : raw == nil
            print("BrowserDeadlineChecks now=\(time) press=\(press) expectedPress=\(time < 1) ok=\(ok)")
            passed = passed && ok
        }
        return passed
    }

    private static func foreignStop(_ input: BrowserPrompt, _ ref: String) async -> Bool {
        let owner = TrialPlanner()
        let other = TrialPlanner()
        precondition(owner.fast === other.fast)
        while owner.fast.state == .loading { await Task.yield() }
        precondition(owner.fast.state == .ready)
        var replies = [BrowserPrompt.Choice]()
        owner.startBrowser(input, deadline: 1) { replies.append($0) }
        await withCheckedContinuation { done in
            DispatchQueue.global().async { entered.wait(); done.resume() }
        }
        let denied: Data? = await withCheckedContinuation { done in
            other.startBrowserProvider(input, deadline: 1) { done.resume(returning: $0) }
        }
        precondition(denied == nil && owner.busy)
        var notifications = 0
        other.stop { notifications += 1 }
        let immediate = notifications == 1
        let held = owner.busy
        release.signal()
        while owner.busy { await Task.yield() }
        let correct = replies == [.press(ref)]
        print("BrowserPortStopChecks immediate=\(immediate) held=\(held) exits=\(notifications)"
              + " ownerReplies=\(replies.count) expectedReplies=1 correct=\(correct)")
        return immediate && held && notifications == 1 && correct
    }
}
