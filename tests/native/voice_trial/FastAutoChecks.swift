import Foundation
import Darwin

// Substitute only the C boundary. Keep TrialPlanner, FastResponse and AutoPlan real.
private let releasePrediction = DispatchSemaphore(value: 0)

func fast_load(_ path: String) -> Bool {
    precondition(CommandLine.arguments.contains("--fast-response"))
    return true
}

func fast_browser(_ prompt: String, _ grammar: String) -> Int32 { fatalError("unexpected browser prediction") }

func fast_label(_ json: String) -> Int32 {
    precondition(CommandLine.arguments.contains("--fast-response"))
    precondition(!json.contains("<") && !json.contains(">"))
    let command = try! JSONDecoder().decode(String.self, from: Data(json.utf8))
    if command == "wait" {
        releasePrediction.wait()
        return 1
    }
    guard command.hasPrefix("<turn|>"), let number = Int32(command.dropFirst(7)) else {
        fatalError("unexpected classifier input")
    }
    return number
}

@main
struct FastAutoChecks {
    @MainActor static func main() async {
        alarm(20)
        let planner = TrialPlanner()
        precondition(VoiceMode.initial(CommandLine.arguments) == .automatic)
        precondition(TrialPlan.request("") == nil)
        precondition(TrialPlan.request("Сверни Safari") == nil)
        precondition(TrialPlan.request("Samantha, открой Safari") == nil)
        guard CommandLine.arguments.contains("--fast-response") else {
            precondition(!FastResponse.enabled && !planner.busy)
            print("FastAutoChecks disabled OK")
            return
        }
        precondition(FastResponse.enabled)
        while FastResponse.shared.state == .loading { await Task.yield() }
        precondition(FastResponse.shared.state == .ready)
        let cases: [(Int32, AutoPlan?)] = [
            (0, .unsupported), (1, .openSafari), (2, .openCalculator),
            (3, .minimizeSafari), (4, .minimizeCalculator), (5, .editDraft),
            (6, .clarify), (7, nil), (-1, nil),
        ]
        for (code, expected) in cases {
            let input = TrialPlan.request("Саманта, <turn|>\(code)")!
            let result: AutoPlan? = await withCheckedContinuation { done in
                planner.startAuto(input) { done.resume(returning: $0) }
            }
            precondition(result == expected && !planner.busy)
        }
        planner.startAuto("wait") { _ in fatalError("result after stop") }
        precondition(planner.busy)
        let concurrent: AutoPlan? = await withCheckedContinuation { done in
            planner.startAuto("<turn|>1") { done.resume(returning: $0) }
        }
        precondition(concurrent == nil && planner.busy)
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            planner.stop { done.resume() }
            precondition(planner.busy)
            releasePrediction.signal()
        }
        precondition(!planner.busy)
        print("FastAutoChecks enabled OK")
    }
}
