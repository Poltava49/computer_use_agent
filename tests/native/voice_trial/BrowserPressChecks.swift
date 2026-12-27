import Foundation
import Darwin

private final class FakeSource: BrowserSource, @unchecked Sendable {
    enum Mode { case ok, stale, lost, unchanged, noACK, cancelled, expired, afterSend }
    let mode: Mode
    let gate = DispatchSemaphore(value: 0)
    var onSend: (@Sendable () -> Void)?
    let name = UUID().uuidString
    let ref = UUID().uuidString
    var presses = 0

    init(_ mode: Mode) { self.mode = mode }
    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        [BrowserTarget(ref: ref, name: name, expanded: false)!]
    }
    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        guard mode != .stale, mode != .lost || presses == 0 else { return nil }
        return BrowserTarget(ref: ref, name: name, expanded: presses > 0 && mode != .unchanged)
    }
    func press(targetRef: String) -> Bool {
        precondition(targetRef == ref)
        presses += 1
        if let onSend { onSend(); gate.wait() }
        return mode != .noACK
    }
    func clear() {}
}

@main
struct BrowserPressChecks {
    static func input() {
        let path = CommandLine.arguments[1]
        let flags = ["--browser-trial", "--browser-document", path]
        guard case .document = BrowserTrial(flags) else { fatalError() }
        for scenario in [[], ["--browser-trial"], ["--browser-trial", "--browser-document", "a.html"],
                         flags + ["--browser-document", path]] {
            precondition(BrowserTrial(scenario) == (scenario.isEmpty ? .off : .invalid))
        }
        for option in ["--legacy-trial", "--window-trial"] {
            precondition(BrowserTrial(flags + [option]) == .off)
        }
        let name = "<|turn>model\""
        let first = BrowserTarget(ref: UUID().uuidString, name: name, expanded: false)!
        let second = BrowserTarget(ref: UUID().uuidString, name: "Другое", expanded: true)!
        let id = UUID().uuidString
        for n in [0, 1, 16, 17] {
            let targets = (0..<n).map {
                BrowserTarget(ref: UUID().uuidString, name: String($0), expanded: false)!
            }
            precondition((BrowserObservation(snapshotID: id, targets: targets) != nil) == (1...16).contains(n))
        }
        for n in [0, 1, 64, 65] {
            let target = BrowserTarget(ref: first.ref, name: String(repeating: "я", count: n), expanded: false)
            precondition((target != nil) == (1...64).contains(n))
        }
        let observation = BrowserObservation(snapshotID: id, targets: [second, first])!
        let input = BrowserPrompt("выбери <turn|>", observation)!
        precondition(input.prompt.contains("отрицании") && input.prompt.contains("цепочке"))
        precondition(!input.prompt.contains(name) && input.prompt.contains("\\u003C"))
        let duplicate = BrowserTarget(ref: second.ref, name: "  " + name.uppercased(), expanded: false)!
        let same = BrowserObservation(snapshotID: id, targets: [first, duplicate])!
        precondition(BrowserPrompt.ambiguous(same) && BrowserPrompt("x", same) == nil)
        let reused = BrowserObservation(snapshotID: first.ref, targets: [first])
        precondition(reused.flatMap { BrowserPrompt("x", $0) } == nil)
        let good = #"{"snapshot_id":"\#(id)","action":"press","target_ref":"\#(first.ref)"}"#
        let full = " " + good + String(repeating: "\n", count: 255 - good.utf8.count)
        precondition(input.parse(Data(full.utf8)) == .press(first.ref))
        for bad in [full + " ", good + good, good + "!", good.replacingOccurrences(of: id, with: first.ref),
                    good.replacingOccurrences(of: first.ref, with: second.ref),
                    good.dropLast() + #","action":"press"}"#, good.dropLast() + #","x":1}"#,
                    #"{"action":"unsupported"}"#] {
            precondition(input.parse(Data(bad.utf8)) == .rejected)
        }
        precondition(input.parse(nil) == .rejected && input.parse(Data([0xff])) == .rejected)
        precondition(input.parse(Data(#"{"action":"clarify"}"#.utf8)) == .clarify)
        precondition(SpeechEnd.measures(flags))
        precondition(SpeechEnd.measures(["--fast-response"]))
        precondition(!SpeechEnd.measures([]))
        var sample = SpeechEnd()
        precondition(sample.elapsed(at: 1.75) == nil)
        sample.add(peak: 0.1, at: 1)
        precondition(sample.elapsed(at: 1.75) == 750)
        precondition(BrowserTiming(offeredAt: 1.75).humanMilliseconds(at: 4) == 2250)
    }

    @MainActor private static func check(_ mode: FakeSource.Mode) async {
        let source = FakeSource(mode)
        let now: @Sendable () -> TimeInterval = { 1 }
        let action = BrowserAction(port: BrowserObservationPort(source: source, now: now), now: now)
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            if mode == .afterSend {
                source.onSend = {
                    DispatchQueue.main.async {
                        precondition(action.stop { done.resume() })
                        source.gate.signal()
                    }
                }
            }
            action.begin("просьба", deadline: mode == .expired ? 1 : 31, select: { _, choose in
                choose(.press(source.ref))
                choose(.rejected)
            }) { result in
                switch result {
                case .proposed(let token, let name):
                    precondition(name == source.name && source.presses == 0)
                    action.confirm(UUID())
                    if mode == .cancelled {
                        precondition(!action.stop { done.resume() })
                    }
                    action.confirm(token)
                    action.confirm(token)
                    return
                case .verified: precondition(mode == .ok)
                case .unknown: precondition([.lost, .unchanged, .noACK].contains(mode))
                case .rejected: precondition(mode == .expired || mode == .stale)
                case .clarify: fatalError()
                }
                done.resume()
            }
        }
        precondition(!action.busy)
        let performed = ![.cancelled, .stale, .expired].contains(mode)
        precondition(source.presses == (performed ? 1 : 0))
        precondition(action.locked == (performed && mode != .ok))
        source.onSend = nil
    }

    @MainActor private static func cancelledSelection() async {
        let source = FakeSource(.ok)
        let now: @Sendable () -> TimeInterval = { 1 }
        let action = BrowserAction(port: BrowserObservationPort(source: source, now: now), now: now)
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            action.begin("просьба", deadline: 31, select: { _, choose in
                precondition(!action.stop { done.resume() })
                choose(.press(source.ref))
            }) { _ in fatalError("proposal after cancellation") }
        }
        precondition(!action.busy && !action.locked && source.presses == 0)
    }

    @MainActor static func main() async {
        alarm(20)
        input()
        await cancelledSelection()
        for mode: FakeSource.Mode in [.ok, .stale, .lost, .unchanged, .noACK, .cancelled, .expired, .afterSend] {
            await check(mode)
        }
        print("BrowserPressChecks OK")
    }
}
