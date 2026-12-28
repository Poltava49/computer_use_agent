import Foundation

enum BrowserProviderChecks {
    static func mapping() {
        var targets = [BrowserTarget]()
        for index in 0..<16 {
            let opened = index == 0 || index == 5
            targets.append(BrowserTarget(ref: UUID().uuidString, name: String(index), expanded: opened)!)
        }
        let snapshot = BrowserObservation(snapshotID: UUID().uuidString, targets: targets)!
        let input = BrowserPrompt("поручение", snapshot)!
        precondition(input.providerGrammar == "root ::= [01BCDEGHIJKLMNOP]")
        for (index, item) in targets.enumerated() {
            let code = Data([UInt8(ascii: "A") + UInt8(index)])
            let value = input.providerCanonical(code)
            if item.expanded {
                precondition(value == nil)
            } else {
                let expected = #"{"snapshot_id":"\#(snapshot.snapshotID)","action":"press","target_ref":"\#(item.ref)"}"#
                precondition(value == Data(expected.utf8) && input.parse(value) == .press(item.ref))
            }
        }
        let reordered = BrowserObservation(snapshotID: UUID().uuidString, targets: targets.reversed())!
        let other = BrowserPrompt("поручение", reordered)!
        let code = Data("B".utf8)
        precondition(other.parse(other.providerCanonical(code)) == .press(targets[14].ref))
        precondition(other.parse(input.providerCanonical(code)) == .rejected)
        let opened = BrowserObservation(snapshotID: UUID().uuidString, targets: [targets[0]])!
        let none = BrowserPrompt("поручение", opened)!
        precondition(none.providerGrammar == "root ::= [01]" && none.providerCanonical(code) == nil)
        let full = " \t\r\nB" + String(repeating: " ", count: 251)
        precondition(input.parse(input.providerCanonical(Data(full.utf8))) == .press(targets[1].ref))
        for bad in ["", " ", "A", "B B", "BB", "a", "b", "В", "Q", "B\u{00a0}", "B\u{0}",
                    "2", full + " ", #"{"action":"unsupported"}"#] {
            precondition(input.providerCanonical(Data(bad.utf8)) == nil)
        }
        precondition(input.providerCanonical(nil) == nil && input.providerCanonical(Data([255])) == nil)
        precondition(input.providerCanonical(Data("0".utf8)) == Data(#"{"action":"unsupported"}"#.utf8))
        precondition(input.providerCanonical(Data("1".utf8)) == Data(#"{"action":"clarify"}"#.utf8))
    }

    @MainActor static func process() async {
        let target = BrowserTarget(ref: UUID().uuidString, name: UUID().uuidString, expanded: false)!
        let snapshot = BrowserObservation(snapshotID: UUID().uuidString, targets: [target])!
        let input = BrowserPrompt("поручение", snapshot)!
        let planner = TrialPlanner(measure: { _, _ in })
        for success in [true, false] {
            let phase: BrowserCheckPhase = success ? .provider_success : .provider_failure
            BrowserCheckTrace.shared.record(phase, .begin)
            let result: Data? = await withCheckedContinuation { done in
                planner.startBrowserProvider(input, spawn: { process, _, pipe in
                    process.executableURL = URL(fileURLWithPath: success ? "/usr/bin/printf" : "/usr/bin/false")
                    if success { process.arguments = ["A"] }
                    process.standardOutput = pipe
                    try process.run()
                }) { done.resume(returning: $0) }
            }
            precondition(success ? input.parse(result) == .press(target.ref) : result == nil)
            BrowserCheckTrace.shared.record(phase, .end)
        }
    }
}
