import Foundation
import Darwin

// Synthetic inputs only. No UI, audio capture, AX port, or action executor.
#if !DIAGNOSTIC_CHECKS
@main
#endif
struct BrowserModelChecks {
    @MainActor static func main() {
        Task { await run() }
        RunLoop.main.run()
    }

    struct Reply {
        let data: Data?
        var malformed = false

        func report(input: BrowserPrompt, ok: Bool, elapsed: TimeInterval, diagnose: Bool) -> String {
            let ms = Int(ceil(elapsed * 1000))
            guard !ok else { return "pass ms=\(ms)" }
            let failure = "fail ms=\(ms)"
            guard diagnose else { return failure }
            let kind: String
            if elapsed >= 30 { kind = "technical" }
            else if malformed { kind = "format" }
            else if let data {
                switch input.parse(data) {
                case .press: kind = "wrong_press"
                case .clarify: kind = "wrong_clarify"
                case .rejected: kind = "wrong_unsupported"
                }
            } else { kind = "technical" }
            return failure + " kind=" + kind
        }
    }

    @MainActor static func evaluate(_ prompt: BrowserPrompt, spawn: TrialPlanner.Spawn? = nil,
                                    timeout: TimeInterval = 30) async -> Reply {
        #if DIAGNOSTIC_CHECKS
        precondition(spawn != nil, "isolated checks require a fake process")
        #endif
        let planner = TrialPlanner(measure: { _, _ in })
        return await withCheckedContinuation { done in
            var finished = false
            var malformed = false
            let receive: (Data?) -> Void = { data in
                guard !finished else { return }
                finished = true
                done.resume(returning: Reply(data: data, malformed: malformed))
            }
            #if COMPACT_MODEL
            planner.startCompactBrowserProvider(prompt,
                deadline: ProcessInfo.processInfo.systemUptime + timeout,
                onMalformed: { malformed = true }, completion: receive)
            #else
            planner.startBrowserProvider(prompt, spawn: spawn, onMalformed: { malformed = true },
                                         completion: receive)
            #endif
            DispatchQueue.main.asyncAfter(deadline: .now() + timeout) {
                guard !finished else { return }
                finished = true
                // TrialPlanner finishes through a weak capture on the main queue.
                planner.stop { [planner] in
                    withExtendedLifetime(planner) { done.resume(returning: Reply(data: nil)) }
                }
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

    static func cases(_ args: [String]) -> [Case] {
        if !args.isEmpty {
            #if COMPACT_MODEL
            let count = args[0] == "--fresh" ? 8 : 5
            #else
            let count = 5
            #endif
            guard args.count == 2, args[0] == "--holdout" || (count == 8 && args[0] == "--fresh"),
                  let data = try? Data(contentsOf: URL(fileURLWithPath: args[1])),
                  let items = try? JSONDecoder().decode([HeldOut].self, from: data),
                  items.count == count else { exit(2) }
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
        var args = Array(CommandLine.arguments.dropFirst())
        #if RESIDENT_MODEL || COMPACT_MODEL
        guard args.first == "--fast-response" else { exit(2) }
        args.removeFirst()
        let started = ProcessInfo.processInfo.systemUptime
        let owner = FastResponse.shared
        while owner.state == .loading {
            guard ProcessInfo.processInfo.systemUptime - started < 60 else { exit(3) }
            try? await Task.sleep(nanoseconds: 10_000_000)
        }
        let warm = ProcessInfo.processInfo.systemUptime - started
        print("load ms=\(Int(ceil(warm * 1000)))")
        guard owner.state == .ready else { exit(3) }
        #endif
        let diagnose = args.first == "--diagnose"
        if diagnose { args.removeFirst() }
        for (names, request, index) in cases(args) {
            let targets = names.compactMap { BrowserTarget(ref: UUID().uuidString, name: $0, expanded: false) }
            guard targets.count == names.count,
                  let observation = BrowserObservation(snapshotID: UUID().uuidString, targets: targets),
                  let input = BrowserPrompt(request, observation) else { exit(2) }
            let start = ProcessInfo.processInfo.systemUptime
            let reply = await evaluate(input)
            let data = reply.data
            let elapsed = ProcessInfo.processInfo.systemUptime - start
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
            print(reply.report(input: input, ok: ok, elapsed: elapsed, diagnose: diagnose))
            failed = failed || !ok
        }
        exit(failed ? 1 : 0)
    }
}
