// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
private struct SystemUIChecks {
    @MainActor
    static func main() async throws {
        let data = try Data(contentsOf: URL(fileURLWithPath: "tests/fixtures/system_ui_cases.json"))
        let cases = try JSONSerialization.jsonObject(with: data) as! [Row]
        precondition(cases.count == 12)
        for row in cases {
            for fault in Fault.allCases { await run(row, fault) }
        }
        for row in cases where row["family"] as? String == "replace_text" {
            await run(row, .none, clear: true)
        }
        print("SystemUIChecks: \(cases.count) fixtures × \(Fault.allCases.count) scenarios + 4 text clears OK")
    }

    @MainActor
    private static func run(_ row: Row, _ fault: Fault, clear: Bool = false) async {
        let before = (row["before"] as! [Row]).map(element)
        var expected = (row["expected_after"] as! [Row]).map(element)
        var action = SystemUIAction.parse(row["action"])!
        var condition = SystemUIPostcondition.parse(row["postcondition"])!
        if clear {
            let ref = action.targetRef
            let index = before.firstIndex { $0.ref == ref }!
            let target = before[index]
            action = .replaceText(targetRef: ref, text: "")
            condition = .textEquals(targetRef: ref, desiredText: "")
            let cleared = SystemUIState(enabled: true, visible: true, focused: true,
                payload: .text(writable: true, protected: false, value: ""), support: [.replaceText])!
            expected = before
            expected[index] = UIElement(systemRef: ref, name: target.name,
                                        role: .textField, state: cleared)!
        }
        let neighbor = row["neighbor_ref"] as! String
        let ui = UIObservation(systemSnapshotID: row["snapshot_id"] as! String, elements: before)!
        let initial = SystemUIObservation(ui: ui, contextRef: row["context_ref"] as! String,
            generation: row["generation"] as! Int, capturedAt: 0, expiresAt: 2)!
        let source = FixtureSource(initial, fault: fault)
        let executor = SystemUIExecutor(source: source, now: { 1 })
        source.cancel = { [weak executor] in executor?.cancel() }
        let denied = await executor.authorizeWindow(UUID(), taskDeadline: 60, deadline: 2)
        precondition(!denied)
        let offer = await executor.offerWindow(deadline: 2)!
        let ungranted = await executor.observe(deadline: 2)
        precondition(ungranted == nil && source.captures == 0)
        let granted = await executor.authorizeWindow(offer.token, taskDeadline: 60, deadline: 2)
        precondition(granted)
        let observed = await executor.observe(deadline: 2)!
        precondition(observed == initial)
        let plan = SystemUIPlan(snapshotID: observed.snapshotID, contextRef: observed.contextRef,
            action: action, postcondition: condition)!
        let proposal = await executor.prepare(plan, from: observed, deadline: 2)!
        precondition(proposal.binding.snapshotID != observed.snapshotID)
        precondition(proposal.consume(UUID()) == nil && source.items == before)
        let confirmed = proposal.consume(proposal.token)!
        precondition(proposal.consume(proposal.token) == nil && source.events.isEmpty)
        let result = await executor.execute(confirmed, deadline: fault == .expired ? 1 : 2)
        if fault != .expired {
            let replay = await executor.execute(confirmed, deadline: 2)
            precondition(replay.status == .rejected && replay.effect == .notSent)
        }
        await executor.revoke()
        switch fault {
        case .none:
            precondition(result.status == .verified && result.effect == .attempted)
            precondition(result.observation?.elements == expected && source.items == expected)
            precondition(result.observation?.snapshotID != proposal.binding.snapshotID)
            let counts = row["expected_counts"] as! [String: Int]
            precondition(source.events == row["expected_order"] as! [String])
            precondition(source.events.filter { $0 == "claim" }.count == counts["claims"])
            precondition(source.events.filter { $0 == "send" }.count == counts["sends"])
            precondition(source.writes == counts["writes"] && before != expected)
            let index = before.firstIndex { $0.ref == neighbor }!
            precondition(source.items[index] == before[index])
        case .expired, .denied, .stale, .cancelBeforeClaim:
            precondition(result.effect == .notSent && result.observation == nil)
            precondition(source.items == before && source.writes == 0 && !executor.locked)
            precondition(!source.events.contains("claim") && !source.events.contains("send"))
            if fault == .cancelBeforeClaim {
                precondition(result.status == .cancelled && source.events == ["read", "revalidate"])
            } else {
                precondition(result.status == .rejected)
                precondition(source.events == (fault == .expired ? [] : ["read"]))
            }
        case .noChange, .noAck, .cancelOnVerify:
            precondition(result.status == .unknown && result.effect == .attempted)
            precondition(result.observation == nil && executor.locked)
            let order = row["expected_order"] as! [String]
            precondition(source.events == (fault == .noAck ? Array(order.dropLast()) : order))
            precondition(source.writes == (fault == .noChange ? 0 : 1))
            precondition(source.items == (fault == .noChange ? before : expected))
            let next = await executor.offerWindow(deadline: 2)
            precondition(next == nil && executor.locked)
        }
    }
}
