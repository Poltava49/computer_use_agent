// Copyright 2026 Computer Use Agent contributors
import Foundation

private typealias Row = [String: Any]

private func element(_ row: Row) -> UIElement {
    let state = row["state"] as! Row
    let fields = state["payload"] as! Row
    let role: UIRole
    let payload: SystemUIState.Payload
    let support: Set<UICapability>
    switch row["role"] as! String {
    case "button":
        role = .button
        payload = .button(expanded: fields["expanded"] as? Bool)
        support = [.press]
    case "text_field":
        role = .textField
        payload = .text(writable: fields["writable"] as! Bool,
                        protected: fields["protected"] as! Bool, value: fields["value"] as? String)
        support = [.replaceText]
    case "scroll_area":
        role = .scrollArea
        payload = .scroll(vertical: fields["vertical"] as! Bool,
                          horizontal: fields["horizontal"] as! Bool)
        support = [.scroll]
    case "other":
        role = .other
        payload = .other
        support = []
    default: fatalError("unexpected fixture role")
    }
    let value = SystemUIState(enabled: state["enabled"] as! Bool,
                              visible: state["visible"] as? Bool, focused: state["focused"] as? Bool,
                              payload: payload, support: support)!
    precondition(value.kind == state["kind"] as! String)
    return UIElement(systemRef: row["ref"] as! String, name: row["name"] as! String,
                     role: role, state: value)!
}

private enum Fault: CaseIterable {
    case none, denied, stale, cancelBeforeClaim, cancelOnVerify, noAck, noChange, expired
}

// Only the serial executor worker accesses mutable state between awaited calls.
// The fixture oracle (expected_after) is never passed to the source.
private final class FixtureSource: SystemUIAuthorizationSource, @unchecked Sendable {
    let original: SystemUIObservation
    let fault: Fault
    var items: [UIElement]
    var events = [String]()
    var writes = 0
    var captures = 0
    var latestObservation: SystemUIObservation?
    var cancel: (@MainActor @Sendable () -> Void)?
    private var offer: UUID?
    private var granted = false
    private var visibleChildren = Set<String>()
    private let childByRegion: [String: String]

    init(_ initial: SystemUIObservation, fault: Fault) {
        original = initial
        items = initial.elements
        self.fault = fault
        if let region = items.first(where: { $0.role == .scrollArea }),
           let child = items.first(where: { $0.role == .other }) {
            childByRegion = [region.ref: child.ref]
        } else { childByRegion = [:] }
    }

    func offerWindow(deadline: TimeInterval) -> SystemUIWindowOffer? {
        let token = UUID()
        offer = token
        return SystemUIWindowOffer(token: token, application: "Fixture", title: "Test")
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval, deadline: TimeInterval) -> Bool {
        guard token == offer else { return false }
        offer = nil
        granted = true
        return true
    }
    func revoke() {
        granted = false
        offer = nil
        latestObservation = nil
    }
    func observe(deadline: TimeInterval) -> SystemUIObservation? {
        guard granted else { return nil }
        captures += 1
        let key = captures == 1 ? original.snapshotID : UUID().uuidString.lowercased()
        let ui = UIObservation(systemSnapshotID: key, elements: items)!
        latestObservation = SystemUIObservation(ui: ui, contextRef: original.contextRef,
            generation: original.generation, capturedAt: 0, expiresAt: 2)
        return latestObservation
    }
    func prepare(plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) -> SystemUIPrepared? {
        guard granted, from == original, from.elements == items,
              let fresh = observe(deadline: deadline),
              let mapped = SystemUIPlan(snapshotID: fresh.snapshotID, contextRef: fresh.contextRef,
                                        action: plan.action, postcondition: plan.postcondition)
        else { return nil }
        return SystemUIPrepared(observation: fresh, plan: mapped, leaseDeadline: 60)
    }
    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead {
        events.append("read")
        guard granted, fault != .denied else { return .denied }
        guard binding.contextRef == original.contextRef,
              binding.snapshotID == latestObservation?.snapshotID,
              let target = items.first(where: { $0.ref == binding.original.ref }) else { return .stale }
        if fault == .stale, case .system(let state) = target.state {
            return .observed(UIElement(systemRef: UUID().uuidString.lowercased(),
                                      name: target.name, role: target.role, state: state)!)
        }
        return .observed(target)
    }
    private func change(_ ref: String, payload: SystemUIState.Payload, visible: Bool? = nil) {
        let index = items.firstIndex { $0.ref == ref }!
        let item = items[index]
        guard case .system(let old) = item.state else { fatalError() }
        let updated = SystemUIState(enabled: old.enabled, visible: visible ?? old.visible,
                                    focused: old.focused, payload: payload, support: old.support)!
        items[index] = UIElement(systemRef: ref, name: item.name, role: item.role, state: updated)!
        writes += 1
    }
    func send(_ confirmed: UIConfirmedAction, claim: @Sendable () -> Bool) -> UIActionAttempt {
        events.append("revalidate")
        guard granted, case .system(let action) = confirmed.action,
              let target = items.first(where: { $0.ref == action.targetRef }),
              target == confirmed.binding.original, case .system(let state) = target.state,
              state.capabilities.contains(action.capability) else { return .notSent }
        if fault == .cancelBeforeClaim { DispatchQueue.main.sync { MainActor.assumeIsolated { cancel?() } } }
        guard claim() else { return .notSent }
        events.append("claim")
        events.append("send")
        if fault != .noChange {
            switch (action, state.payload) {
            case (.press(let ref), .button(let expanded?)):
                change(ref, payload: .button(expanded: !expanded))
            case (.replaceText(let ref, let text), .text(true, false, _)):
                change(ref, payload: .text(writable: true, protected: false, value: text))
            case (.scroll(let ref, .down), .scroll(true, _)):
                let child = childByRegion[ref]!
                visibleChildren.insert(child)
                change(child, payload: .other, visible: visibleChildren.contains(child))
            default: fatalError("unexpected dispatch")
            }
        }
        return .attempted(ack: fault != .noAck)
    }
    func verify(_ confirmed: UIConfirmedAction, deadline: TimeInterval) -> Bool? {
        events.append("verify")
        if fault == .cancelOnVerify {
            DispatchQueue.main.sync { MainActor.assumeIsolated { cancel?() } }
            return nil
        }
        return verify(confirmed.postcondition.system!, from: original, deadline: deadline)
    }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation,
                deadline: TimeInterval) -> Bool? {
        guard granted, from.contextRef == original.contextRef,
              let fresh = observe(deadline: deadline) else { return nil }
        return condition.matches(fresh.elements.first { $0.ref == condition.targetRef })
    }
}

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
