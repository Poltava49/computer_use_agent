import Foundation

enum UIAction: Sendable {
    case setBoolean(UIBooleanProperty, Bool)
    case system(SystemUIAction)
}

struct UIBinding: Equatable, Sendable {
    let snapshotID: String
    let original: UIElement
    let contextRef: String?
    init(snapshotID: String, original: UIElement, contextRef: String? = nil) {
        self.snapshotID = snapshotID; self.original = original; self.contextRef = contextRef
    }
}

struct UIPostcondition: Equatable, Sendable {
    let state: UIElementState?
    let system: SystemUIPostcondition?
    init(state: UIElementState) { self.state = state; system = nil }
    init(system: SystemUIPostcondition) { self.system = system; state = nil }
}

struct UIConfirmedAction: Sendable {
    let binding: UIBinding
    let action: UIAction
    let postcondition: UIPostcondition
    let deadline: TimeInterval
    fileprivate let permit: ActionPermit

    private init(binding: UIBinding, action: UIAction,
                 postcondition: UIPostcondition, deadline: TimeInterval,
                 permit: ActionPermit) {
        self.binding = binding
        self.action = action
        self.postcondition = postcondition
        self.deadline = deadline
        self.permit = permit
    }

    func configureSystemClaim(_ bounds: SystemUIBoundary.SendBounds) {
        SystemUIBoundary.configureClaim(permit, bounds: bounds)
    }
    func sharesPermit(_ other: ActionPermit) -> Bool { permit === other }
    func limitingDeadline(to value: TimeInterval) -> Self? {
        guard value.isFinite else { return nil }
        return .confirmed(binding: binding, action: action, postcondition: postcondition,
                          deadline: min(deadline, value), permit: permit)
    }

    fileprivate static func confirmed(binding: UIBinding, action: UIAction,
                                      postcondition: UIPostcondition,
                                      deadline: TimeInterval,
                                      permit: ActionPermit) -> Self {
        Self(binding: binding, action: action, postcondition: postcondition,
             deadline: deadline, permit: permit)
    }
}

@MainActor
final class UIProposal {
    let token = UUID()
    let binding: UIBinding
    let action: UIAction
    let postcondition: UIPostcondition
    let deadline: TimeInterval
    private let permit: ActionPermit
    private var consumed = false

    init?(observation: UIObservation, targetRef: String, action: UIAction,
          deadline: TimeInterval, permit: ActionPermit) {
        guard deadline.isFinite,
              let original = observation.elements.first(where: { $0.ref == targetRef })
        else { return nil }
        let state: UIElementState
        switch action {
        case .setBoolean(.expanded, true):
            guard original.role == .button, original.state == .expandable(false),
                  original.capabilities.contains(.expand) else { return nil }
            state = .expandable(true)
        case .setBoolean(.checked, let desired):
            guard original.role == .checkbox, case .checked(let before) = original.state,
                  before != desired, original.capabilities.contains(.setChecked)
            else { return nil }
            state = .checked(desired)
        default: return nil
        }
        binding = UIBinding(snapshotID: observation.snapshotID, original: original)
        self.action = action
        postcondition = UIPostcondition(state: state)
        self.deadline = deadline
        self.permit = permit
    }

    init?(observation: SystemUIObservation, plan: SystemUIPlan,
          deadline: TimeInterval, permit: ActionPermit) {
        guard deadline.isFinite, plan.valid(in: observation),
              let original = observation.elements.first(where: { $0.ref == plan.action.targetRef })
        else { return nil }
        binding = UIBinding(snapshotID: observation.snapshotID, original: original,
                            contextRef: observation.contextRef)
        action = .system(plan.action)
        postcondition = UIPostcondition(system: plan.postcondition)
        self.deadline = deadline; self.permit = permit
    }

    func consume(_ token: UUID) -> UIConfirmedAction? {
        guard !consumed, token == self.token else { return nil }
        consumed = true
        return .confirmed(binding: binding, action: action, postcondition: postcondition,
                          deadline: deadline, permit: permit)
    }
}

enum UIActionRead: Sendable {
    case observed(UIElement), stale, denied, unavailable
}

enum UIActionAttempt: Sendable {
    case notSent, attempted(ack: Bool)
}

protocol UIActionPort: AnyObject, Sendable {
    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead
    func send(_ confirmed: UIConfirmedAction,
              claim: @Sendable () -> Bool) -> UIActionAttempt
    func verify(_ confirmed: UIConfirmedAction, deadline: TimeInterval) -> Bool?
}

extension UIActionPort {
    func verify(_ confirmed: UIConfirmedAction, deadline: TimeInterval) -> Bool? {
        guard let desired = confirmed.postcondition.state,
              case .observed(let after) = read(confirmed.binding, deadline: deadline)
        else { return nil }
        return after.ref == confirmed.binding.original.ref &&
            after.name == confirmed.binding.original.name &&
            after.role == confirmed.binding.original.role && after.state == desired
    }
}

enum UIActionResult: Equatable, Sendable { case rejected, verified, unknown }

// Execution stays on the owner's serial worker. Only the sticky session lock
// is also changed by cancellation on the main actor.
final class UIActionExecutor: @unchecked Sendable {
    private let lock = NSLock()
    private var unknown = false
    private let now: @Sendable () -> TimeInterval

    init(now: @escaping @Sendable () -> TimeInterval = {
        ProcessInfo.processInfo.systemUptime
    }) {
        self.now = now
    }

    var locked: Bool { lock.withLock { unknown } }

    func markUnknown() { lock.withLock { unknown = true } }

    func execute(_ confirmed: UIConfirmedAction, port: UIActionPort) -> UIActionResult {
        let gate = confirmed.permit
        let expiry = confirmed.deadline
        func current() -> Bool {
            let instant = now()
            return !locked && !gate.isCancelled && expiry.isFinite &&
                instant.isFinite && instant < expiry
        }
        func uncertain() -> UIActionResult {
            markUnknown()
            return .unknown
        }
        guard !locked, !gate.sent, current() else { return .rejected }
        guard case .observed(let before) = port.read(confirmed.binding, deadline: expiry),
              before == confirmed.binding.original, current() else { return .rejected }
        let attempt = port.send(confirmed) { [self, now] in
            guard !locked else { return false }
            // The clock is checked while ActionPermit owns its atomic claim lock.
            // Infinity maps invalid time to a failed comparison, including -infinity.
            return gate.claim(before: expiry) {
                let instant = now()
                return instant.isFinite ? instant : .infinity
            }
        }
        switch attempt {
        case .notSent:
            return gate.sent ? uncertain() : .rejected
        case .attempted(let ack):
            guard ack, gate.sent, current() else { return uncertain() }
            guard port.verify(confirmed, deadline: expiry) == true,
                  current() else { return uncertain() }
            return .verified
        }
    }
}

// This adapter preserves the existing native browser validation and claim boundary.
// Other UI capabilities are deliberately unavailable through the browser port.
final class BrowserUIActionPort: UIActionPort, @unchecked Sendable {
    private let port: BrowserPort
    private(set) var lastFailure: BrowserDiagnostic?

    init(port: BrowserPort) { self.port = port }

    func read(_ binding: UIBinding, deadline: TimeInterval) -> UIActionRead {
        guard binding.original.role == .button,
              binding.original.state == .expandable(false) else { return .unavailable }
        let validation = port.validate(snapshotID: binding.snapshotID,
                                       targetRef: binding.original.ref, deadline: deadline)
        let stage: BrowserStage
        let reason: BrowserReason
        let result: UIActionRead
        switch validation {
        case .ready, .expanded:
            stage = validation == .ready ? .pressNotSent : .validateExpanded
            reason = validation == .ready ? .notSent : .expanded
            result = .observed(UIElement(ref: binding.original.ref,
                                        name: binding.original.name, role: .button,
                                        state: .expandable(validation == .expanded))!)
        case .stale:
            stage = .validateStale; reason = .stale; result = .stale
        case .denied:
            stage = .validateDenied; reason = .denied; result = .denied
        case .unavailable:
            stage = .validateUnavailable; reason = .unavailable; result = .unavailable
        }
        lastFailure = BrowserDiagnostic(stage: stage, reason: port.lastFailure ?? reason)
        return result
    }

    func send(_ confirmed: UIConfirmedAction,
              claim: @Sendable () -> Bool) -> UIActionAttempt {
        guard confirmed.binding.original.role == .button,
              confirmed.binding.original.state == .expandable(false),
              case .setBoolean(.expanded, true) = confirmed.action,
              confirmed.postcondition.state == .expandable(true) else { return .notSent }
        let attempt = port.press(snapshotID: confirmed.binding.snapshotID,
                                 targetRef: confirmed.binding.original.ref, claim: claim)
        switch attempt {
        case .notSent:
            lastFailure = BrowserDiagnostic(stage: .pressNotSent,
                                            reason: port.lastFailure ?? .notSent)
            return .notSent
        case .attempted(let ack): return .attempted(ack: ack)
        }
    }
}

@MainActor
final class BrowserAction {
    enum Result {
        case proposed(UUID, String), clarify, rejected, verified, unknown
    }
    typealias Select = (BrowserPrompt, @escaping (BrowserPrompt.Choice) -> Void) -> Void

    private let worker = DispatchQueue(label: "samantha.browser")
    private let port: BrowserPort
    private let now: @Sendable () -> TimeInterval
    private let executor: UIActionExecutor
    private var permit: ActionPermit?
    private var proposal: UIProposal?
    private var onReject: ((BrowserDiagnostic) -> Void)?
    private var callback: ((Result) -> Void)?
    private var waiters: [() -> Void] = []
    private var stopping = false
    var locked: Bool { executor.locked }
    var busy: Bool { permit != nil }

    init(port: BrowserPort, now: @escaping @Sendable () -> TimeInterval = {
        ProcessInfo.processInfo.systemUptime
    }) {
        self.port = port
        self.now = now
        executor = UIActionExecutor(now: now)
    }

    func begin(_ request: String, deadline: TimeInterval, select: @escaping Select,
               onReject: @escaping (BrowserDiagnostic) -> Void = { _ in },
               result: @escaping (Result) -> Void) {
        let refusal: BrowserDiagnostic?
        if busy { refusal = BrowserDiagnostic(stage: .begin, reason: .busy) }
        else if locked { refusal = BrowserDiagnostic(stage: .begin, reason: .locked) }
        else if !(now() < deadline) { refusal = BrowserDiagnostic(stage: .deadline, reason: .expired) }
        else { refusal = nil }
        if let refusal {
            onReject(refusal)
            result(.rejected)
            return
        }
        let gate = ActionPermit()
        permit = gate
        callback = result
        self.onReject = onReject
        worker.async { [port, now] in
            let snapshot = !gate.isCancelled && now() < deadline ? port.observe(deadline: deadline) : nil
            let failure = port.lastFailure
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                guard let snapshot, self.now() < deadline else {
                    self.finish(.rejected, deadline, BrowserDiagnostic(stage: .observe, reason: failure ?? .observationFailed))
                    return
                }
                if BrowserPrompt.ambiguous(snapshot) { self.finish(.clarify, deadline); return }
                guard let prompt = BrowserPrompt(request, snapshot) else {
                    self.finish(.rejected, deadline, BrowserDiagnostic(stage: .input, reason: .invalidInput))
                    return
                }
                var consumed = false
                select(prompt) { [weak self] choice in
                    guard let self, self.permit === gate, !self.stopping, !consumed else { return }
                    consumed = true
                    guard self.now() < deadline else {
                        self.finish(.rejected, deadline, BrowserDiagnostic(stage: .deadline, reason: .expired))
                        return
                    }
                    guard case .press(let ref) = choice else {
                        self.finish(choice == .clarify ? .clarify : .rejected, deadline,
                                    BrowserDiagnostic(stage: .select, reason: .selectionRejected))
                        return
                    }
                    guard let target = snapshot.targets.first(where: { $0.ref == ref }) else {
                        self.finish(.rejected, deadline, BrowserDiagnostic(stage: .select, reason: .invalidTarget))
                        return
                    }
                    guard !target.expanded else {
                        self.finish(.rejected, deadline, BrowserDiagnostic(stage: .select, reason: .alreadyExpanded))
                        return
                    }
                    guard let proposal = UIProposal(observation: snapshot.ui, targetRef: ref,
                                                    action: .setBoolean(.expanded, true),
                                                    deadline: deadline, permit: gate) else {
                        self.finish(.rejected, deadline,
                                    BrowserDiagnostic(stage: .select, reason: .invalidTarget))
                        return
                    }
                    self.proposal = proposal
                    self.callback?(.proposed(proposal.token, target.name))
                }
            }
        }
    }

    func confirm(_ token: UUID) {
        guard let gate = permit, !stopping,
              let confirmed = proposal?.consume(token) else { return }
        proposal = nil
        worker.async { [port, executor] in
            let adapter = BrowserUIActionPort(port: port)
            let outcome: Result
            switch executor.execute(confirmed, port: adapter) {
            case .rejected: outcome = .rejected
            case .verified: outcome = .verified
            case .unknown: outcome = .unknown
            }
            let diagnostic = adapter.lastFailure ?? BrowserDiagnostic(stage: .deadline, reason: .expired)
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                self.finish(outcome, confirmed.deadline, diagnostic)
            }
        }
    }

    @discardableResult
    func stop(onExit: (() -> Void)? = nil) -> Bool {
        guard let permit else { onExit?(); return false }
        let sent = permit.cancel()
        if sent { executor.markUnknown() }
        if let onExit { waiters.append(onExit) }
        callback = nil
        onReject = nil
        if !stopping { finish(.rejected, 0) }
        return sent
    }

    private func finish(_ result: Result, _ expiry: TimeInterval,
                        _ diagnostic: BrowserDiagnostic? = nil) {
        stopping = true
        proposal = nil
        worker.async { [port] in
            port.clear()
            DispatchQueue.main.async {
                let late: Result = self.permit?.sent == true ? .unknown : .rejected
                let instant = self.now()
                let inTime = instant.isFinite && instant < expiry
                let outcome = inTime ? result : late
                if case .unknown = outcome { self.executor.markUnknown() }
                let callback = self.callback
                let onReject = self.onReject
                let waiters = self.waiters
                self.callback = nil
                self.onReject = nil
                self.waiters = []
                self.permit = nil
                self.stopping = false
                if case .rejected = outcome, callback != nil {
                    onReject?(inTime ? (diagnostic ?? BrowserDiagnostic(stage: .observe, reason: .unknownReason))
                                     : BrowserDiagnostic(stage: .deadline, reason: .expired))
                }
                callback?(outcome)
                for waiter in waiters { waiter() }
            }
        }
    }
}
