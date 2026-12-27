import Foundation
import Darwin

// Only send mutates these fields. Reads never synthesize the requested postcondition.
private final class Store: UIActionPort, @unchecked Sendable {
    enum Fault {
        case none, stale, denied, unavailable, renamed, replaced, wrongRole, changed
        case lostBinding, cancelBefore, expiredRead, expiredPost, noAck, noChange
        case neighbor, postLost, postRename, postRef, postRole, postProperty
        case claimedNotSent, attemptedWithoutClaim, cancelAndFail
    }
    let before: UIElement
    let snapshot: UIObservation
    let property: UIBooleanProperty
    let desired: Bool
    var item: UIElement
    var neighbor = false
    var fault = Fault.none
    let permit = ActionPermit()
    var time: TimeInterval = 2
    var claimTime: TimeInterval?
    var events = [String]()
    var claims = 0
    var sends = 0
    var writes = 0
    var inspectLock: (() -> Void)?

    init(_ property: UIBooleanProperty = .checked, _ desired: Bool = true,
         names: (String, String) = ("Остров", "Берег"), targetFirst: Bool = false) {
        self.property = property
        self.desired = desired
        let button = property == .expanded
        let target = UIElement(ref: UUID().uuidString, name: names.0, role: button ? .button : .checkbox,
                               state: button ? .expandable(false) : .checked(!desired))!
        let other = UIElement(ref: UUID().uuidString, name: names.1, role: .checkbox, state: .checked(false))!
        before = target
        item = target
        let ordered = targetFirst ? [target, other] : [other, target]
        snapshot = UIObservation(snapshotID: UUID().uuidString, elements: ordered)!
    }

    @MainActor func confirmation() -> UIConfirmedAction {
        let proposal = UIProposal(observation: snapshot, targetRef: before.ref,
                                  action: .setBoolean(property, desired), deadline: 31, permit: permit)!
        precondition(proposal.consume(UUID()) == nil)
        let result = proposal.consume(proposal.token)!
        precondition(proposal.consume(proposal.token) == nil)
        precondition(result.binding.original == before && result.binding.snapshotID == snapshot.snapshotID)
        precondition(result.deadline == 31)
        let expected: UIElementState = property == .expanded ? .expandable(true) : .checked(desired)
        precondition(result.postcondition.state == expected)
        return result
    }

    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead {
        inspectLock?()
        precondition(binding.original == before && binding.snapshotID == snapshot.snapshotID && deadline == 31)
        events.append("read")
        switch fault {
        case .stale: return .stale
        case .denied: return .denied
        case .unavailable: return .unavailable
        case .expiredRead: time = deadline
        case .postLost where sends > 0: return .unavailable
        case .expiredPost where sends > 0: time = deadline
        case .changed:
            return .observed(UIElement(ref: item.ref, name: item.name, role: .checkbox, state: .checked(true))!)
        case .postProperty where sends > 0:
            return .observed(UIElement(ref: item.ref, name: item.name, role: .checkbox, state: .readOnly)!)
        default: break
        }
        let rename = fault == .renamed || (fault == .postRename && sends > 0)
        let replace = fault == .replaced || (fault == .postRef && sends > 0)
        let role = fault == .wrongRole || (fault == .postRole && sends > 0)
        return .observed(UIElement(ref: replace ? UUID().uuidString : item.ref,
                                   name: rename ? "Иное" : item.name,
                                   role: role ? .button : item.role,
                                   state: role ? .expandable(sends > 0) : item.state)!)
    }

    func send(_ confirmed: UIConfirmedAction, claim: @Sendable () -> Bool) -> UIActionAttempt {
        inspectLock?()
        events.append("send")
        precondition(confirmed.binding.original == before && confirmed.binding.snapshotID == snapshot.snapshotID)
        events.append("recheck")
        guard fault != .lostBinding, item == before else { return .notSent }
        if fault == .attemptedWithoutClaim { return .attempted(ack: true) }
        if fault == .cancelBefore { _ = permit.cancel() }
        let saved = time
        if let claimTime { time = claimTime }
        events.append("claim")
        let allowed = claim()
        time = saved
        guard allowed else { return .notSent }
        claims += 1
        precondition(!claim())
        if fault == .claimedNotSent { return .notSent }
        sends += 1
        events.append("dispatch")
        if fault == .noChange { return .attempted(ack: true) }
        if fault == .neighbor {
            neighbor.toggle()
        } else {
            let newState: UIElementState
            switch confirmed.action {
            case .setBoolean(let key, let value):
                precondition(key == property && value == desired)
                newState = key == .expanded ? .expandable(value) : .checked(value)
            case .system:
                preconditionFailure("Unexpected system action in legacy fixture")
            }
            precondition(item.state != newState)
            item = UIElement(ref: item.ref, name: item.name, role: item.role, state: newState)!
        }
        writes += 1
        events.append("write")
        if fault == .cancelAndFail { precondition(permit.cancel()) }
        return .attempted(ack: fault != .noAck && fault != .cancelAndFail)
    }
}

@MainActor
private func proposals() {
    func requireSendable<T: Sendable>(_: T.Type) {}
    requireSendable(UIConfirmedAction.self)
    let roles: [(UIRole, UIElementState)] = [
        (.button, .expandable(false)), (.button, .expandable(true)), (.button, .readOnly),
        (.checkbox, .checked(false)), (.checkbox, .checked(true)), (.checkbox, .readOnly),
        (.text, .readOnly)
    ]
    for (role, state) in roles {
        let item = UIElement(ref: UUID().uuidString, name: "Цель", role: role, state: state)!
        let page = UIObservation(snapshotID: UUID().uuidString, elements: [item])!
        for key in [UIBooleanProperty.expanded, .checked] {
            for desired in [false, true] {
                let allowed = key == .expanded ? (state == .expandable(false) && desired)
                                               : state == .checked(!desired)
                for deadline: TimeInterval in [31, .nan, .infinity, -.infinity] {
                    for ref in [item.ref, UUID().uuidString] {
                        let proposal = UIProposal(observation: page, targetRef: ref,
                                                  action: .setBoolean(key, desired),
                                                  deadline: deadline, permit: ActionPermit())
                        precondition((proposal != nil) == (ref == item.ref && allowed && deadline.isFinite))
                    }
                }
            }
        }
    }
}

@MainActor
private func transitions() {
    for (property, desired) in [(UIBooleanProperty.expanded, true), (.checked, false), (.checked, true)] {
        for names in [("Остров", "Берег"), ("Новые поезда", "Пересадки")] {
            for first in [false, true] {
                let store = Store(property, desired, names: names, targetFirst: first)
                let executor = UIActionExecutor(now: { store.time })
                store.inspectLock = { precondition(!executor.locked) }
                let action = store.confirmation()
                let copy = action
                precondition(executor.execute(action, port: store) == .verified)
                precondition(store.events == ["read", "send", "recheck", "claim", "dispatch", "write", "read"])
                precondition(store.item.state == action.postcondition.state && !store.neighbor && store.permit.sent)
                store.item = store.before
                precondition(executor.execute(copy, port: store) != .verified)
                precondition(store.claims == 1 && store.sends == 1 && store.writes == 1 && store.item == store.before)
                store.inspectLock = nil
            }
        }
    }
}

@MainActor
private func failures() {
    let pre: [Store.Fault] = [.stale, .denied, .unavailable, .changed, .wrongRole, .renamed,
                              .replaced, .lostBinding, .cancelBefore, .expiredRead]
    for fault in pre {
        let store = Store()
        store.fault = fault
        let executor = UIActionExecutor(now: { store.time })
        precondition(executor.execute(store.confirmation(), port: store) == .rejected)
        precondition(!executor.locked && store.sends == 0 && store.writes == 0 && store.claims == 0)
        precondition(!store.permit.sent && store.item == store.before)
    }
    for time: TimeInterval in [31, 32, .nan, .infinity, -.infinity] {
        let store = Store()
        let executor = UIActionExecutor(now: { store.time })
        let action = store.confirmation()
        store.claimTime = time
        precondition(executor.execute(action, port: store) == .rejected)
        precondition(store.events == ["read", "send", "recheck", "claim"])
        precondition(!store.permit.sent && store.claims == 0 && store.sends == 0 && store.writes == 0)
        store.time = time
        let fresh = store.confirmation()
        let before = store.events
        precondition(executor.execute(fresh, port: store) == .rejected && store.events == before)
    }
    let post: [Store.Fault] = [.expiredPost, .noChange, .neighbor, .postLost, .postRename, .postRole,
                               .postRef, .postProperty, .noAck, .cancelAndFail, .claimedNotSent,
                               .attemptedWithoutClaim]
    for fault in post {
        let store = Store()
        store.fault = fault
        let executor = UIActionExecutor(now: { store.time })
        precondition(executor.execute(store.confirmation(), port: store) == .unknown)
        precondition(executor.locked)
        let attempted = fault != .claimedNotSent && fault != .attemptedWithoutClaim
        precondition(store.sends == (attempted ? 1 : 0))
        precondition(store.claims == (fault == .attemptedWithoutClaim ? 0 : 1))
        precondition(store.writes == (attempted && fault != .noChange ? 1 : 0))
        precondition(store.neighbor == (fault == .neighbor))
        if fault == .noAck || fault == .cancelAndFail { precondition(store.item.state == .checked(true)) }
        // A fresh snapshot, token and permit must not bypass an unknown session.
        store.time = 2
        let fresh = Store(.checked, false)
        let other = fresh.confirmation()
        precondition(executor.execute(other, port: fresh) != .verified)
        executor.markUnknown()
        precondition(executor.locked && fresh.events.isEmpty && !fresh.permit.sent)
        precondition(fresh.claims == 0 && fresh.sends == 0 && fresh.writes == 0)
    }
}

// Real browser consumer over a mutable source, with expiry during final cleanup.
private final class Page: BrowserSource, @unchecked Sendable {
    enum Mode { case success, unchanged, late, replaced, cancelled }
    let mode: Mode
    let ref = UUID().uuidString
    let gate = DispatchSemaphore(value: 0)
    var onSend: (() -> Void)?
    var events = [String]()
    var expanded = false
    private let lock = NSLock()
    private var time: TimeInterval = 2
    var now: TimeInterval { lock.withLock { time } }

    init(_ mode: Mode) { self.mode = mode }

    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        events.append("observe")
        return [BrowserTarget(ref: ref, name: "Подробности", expanded: expanded)!]
    }

    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        precondition(targetRef == ref)
        if mode == .replaced && events.last == "before" {
            events.append("replaced")
            return nil
        }
        events.append(expanded ? "after" : "before")
        return BrowserTarget(ref: ref, name: "Подробности", expanded: expanded)
    }

    func press(targetRef: String) -> Bool {
        precondition(targetRef == ref && !expanded)
        events.append("press")
        if mode != .unchanged { expanded = true }
        if let onSend { onSend(); gate.wait() }
        return mode != .cancelled
    }

    func clear() {
        guard !events.isEmpty else { return }
        events.append("clear")
        if mode == .late { lock.withLock { time = 31 } }
    }
}

@MainActor
private func integration(_ mode: Page.Mode) async {
    let source = Page(mode)
    let port = BrowserObservationPort(source: source, now: { source.now })
    let checkbox = Store().confirmation()
    let adapter = BrowserUIActionPort(port: port)
    guard case .unavailable = adapter.read(checkbox.binding, deadline: 31),
          case .notSent = adapter.send(checkbox, claim: { fatalError("checkbox sent to Safari") })
    else { fatalError() }
    precondition(source.events.isEmpty)
    let action = BrowserAction(port: port, now: { source.now })
    var notifications = 0
    var proposals = 0
    var failure: BrowserDiagnostic?
    await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
        if mode == .cancelled {
            source.onSend = {
                DispatchQueue.main.async {
                    precondition(action.stop { notifications += 1 })
                    precondition(action.stop { notifications += 1; done.resume() })
                    precondition(action.locked && action.busy && notifications == 0)
                    source.gate.signal()
                }
            }
        }
        action.begin("Раскрой подробности", deadline: 31, select: { _, choose in
            choose(.press(source.ref))
            choose(.rejected)
        }, onReject: { failure = $0 }) { result in
            switch result {
            case .proposed(let token, _):
                proposals += 1
                action.confirm(UUID())
                action.confirm(token)
                action.confirm(token)
                return
            case .verified: precondition(mode == .success)
            case .rejected: precondition(mode == .replaced && failure?.stage == .pressNotSent)
            case .unknown: precondition(mode == .unchanged || mode == .late)
            case .clarify: fatalError()
            }
            done.resume()
        }
    }
    source.onSend = nil
    precondition(proposals == 1 && !action.busy)
    precondition(notifications == (mode == .cancelled ? 2 : 0))
    let prefix = ["observe", "before"]
    switch mode {
    case .success, .late:
        precondition(source.events == prefix + ["before", "press", "after", "clear"])
    case .unchanged:
        precondition(source.events == prefix + ["before", "press", "before", "clear"])
    case .replaced:
        precondition(source.events == prefix + ["replaced", "clear"])
    case .cancelled:
        precondition(source.events == prefix + ["before", "press", "clear"])
    }
    precondition(action.locked == (mode != .success && mode != .replaced))
    if action.locked {
        let events = source.events
        action.stop()
        var denied = false
        action.begin("Повтор", deadline: 60, select: { _, _ in fatalError() }) {
            if case .rejected = $0 { denied = true }
        }
        precondition(denied && action.locked && source.events == events)
    }
}

@main
@MainActor
struct UIActionChecks {
    static func main() async {
        alarm(20)
        proposals()
        transitions()
        failures()
        for mode in [Page.Mode.success, .unchanged, .late, .replaced, .cancelled] {
            await integration(mode)
        }
        print("UIActionChecks OK")
    }
}
