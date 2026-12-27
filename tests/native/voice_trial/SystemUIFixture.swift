// Copyright 2026 Computer Use Agent contributors
import Foundation

typealias Row = [String: Any]

func element(_ row: Row) -> UIElement {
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

enum Fault: CaseIterable {
    case none, denied, stale, cancelBeforeClaim, cancelOnVerify, noAck, noChange, expired
}

// Only the serial executor worker accesses mutable state between awaited calls.
// The fixture oracle (expected_after) is never passed to the source.
final class FixtureSource: SystemUIAuthorizationSource, @unchecked Sendable {
    let original: SystemUIObservation
    let fault: Fault
    var items: [UIElement]
    var events = [String]()
    var writes = 0
    var captures = 0
    var offers = 0
    var authorizations = 0
    var refuseAuthorization = false
    var taskDeadline: TimeInterval?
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
        offers += 1
        let token = UUID()
        offer = token
        return SystemUIWindowOffer(token: token, application: "Fixture", title: "Test")
    }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval, deadline: TimeInterval) -> Bool {
        authorizations += 1
        self.taskDeadline = taskDeadline
        guard !refuseAuthorization, token == offer else { return false }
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
            generation: original.generation + captures - 1,
            capturedAt: original.capturedAt, expiresAt: original.expiresAt)
        return latestObservation
    }
    func prepare(plan: SystemUIPlan, from: SystemUIObservation,
                 deadline: TimeInterval) -> SystemUIPrepared? {
        guard granted, from == original, from.elements == items,
              let fresh = observe(deadline: deadline),
              let mapped = SystemUIPlan(snapshotID: fresh.snapshotID, contextRef: fresh.contextRef,
                                        action: plan.action, postcondition: plan.postcondition)
        else { return nil }
        return SystemUIPrepared(observation: fresh, plan: mapped, leaseDeadline: original.capturedAt + 60)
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
