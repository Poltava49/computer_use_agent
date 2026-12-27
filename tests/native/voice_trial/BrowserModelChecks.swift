import Foundation
import Darwin

// Synthetic inputs only. No UI, audio capture, AX port, or action executor.
@main
struct BrowserModelChecks {
    @MainActor static func main() {
        Task { await run() }
        RunLoop.main.run()
    }

    // Inspect the canonical result to distinguish an actual refusal from a process failure.
    @MainActor static func evaluate(_ prompt: BrowserPrompt) async -> Data? {
        let planner = TrialPlanner(measure: { _, _ in })
        return await withCheckedContinuation { done in
            var finished = false
            planner.startBrowserProvider(prompt) { data in
                guard !finished else { return }
                finished = true
                done.resume(returning: data)
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 30) {
                guard !finished else { return }
                finished = true
                planner.stop { done.resume(returning: nil) }
            }
        }
    }

    typealias Case = ([String], String, Int?)

    private struct HeldOut: Decodable {
        let names: [String]
        let request: String
        let expected: String
        let target_index: Int?

        func validated() -> Case? {
            guard (1...16).contains(names.count), !request.isEmpty,
                  request.unicodeScalars.count <= 256 else { return nil }
            switch (expected, target_index) {
            case ("press", let index?) where names.indices.contains(index): return (names, request, index)
            case ("unsupported", nil): return (names, request, nil)
            case ("clarify", nil): return (names, request, -1)
            default: return nil
            }
        }
    }

    static func cases() -> [Case] {
        if CommandLine.arguments.count > 1 {
            guard CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--holdout",
                  let data = try? Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[2])),
                  let items = try? JSONDecoder().decode([HeldOut].self, from: data),
                  items.count == 5 else { exit(2) }
            let cases = items.compactMap { $0.validated() }
            guard cases.count == items.count else { exit(2) }
            return cases
        }
        return [
            (["Полярный свет", "Синий камень"], "Раскрой Полярный свет", 0),
            (["Синий камень", "Полярный свет"], "Раскрой Полярный свет", 1),
            (["Белое озеро", "Речной порт"], "Покажи мне раздел Речной порт", 1),
            (["Полярный свет", "Синий камень"], "Не раскрывай Синий камень", nil),
            (["Белое озеро", "Речной порт"], "Раскрой Белое озеро и Речной порт", nil),
            (["Синий камень", "Речной порт"], "Раскрой раздел", -1),
            (["Морской берег", "Зимний лес"], "Зимний лес раскрывать не надо", nil),
            (["Мост", "Старый город"], "Не надо открывать Мост", nil),
            (["Облака", "Клевер"], "Можешь развернуть раздел Облака?", 0),
        ]
    }

    @MainActor static func run() async {
        var failed = false
        for (names, request, index) in cases() {
            let targets = names.compactMap { BrowserTarget(ref: UUID().uuidString, name: $0, expanded: false) }
            guard targets.count == names.count,
                  let observation = BrowserObservation(snapshotID: UUID().uuidString, targets: targets),
                  let input = BrowserPrompt(request, observation) else { exit(2) }
            let start = ProcessInfo.processInfo.systemUptime
            let data = await evaluate(input)
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            let ms = Int(ceil(elapsed * 1000))
            let match: Bool
            switch index {
            case .none:
                let raw = data.flatMap { String(data: $0, encoding: .utf8) }
                match = raw?.trimmingCharacters(in: .whitespacesAndNewlines) == #"{"action":"unsupported"}"#
                    && input.parse(data) == .rejected
            case -1: match = input.parse(data) == .clarify
            case .some(let position): match = input.parse(data) == .press(targets[position].ref)
            }
            let ok = match && elapsed < 30
            print("\(ok ? "pass" : "fail") ms=\(ms)")
            failed = failed || !ok
        }
        exit(failed ? 1 : 0)
    }
}
