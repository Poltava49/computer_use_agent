import Foundation

@MainActor
final class BrowserAction {
    enum Result {
        case proposed(UUID, String), clarify, rejected, verified, unknown
    }
    typealias Select = (BrowserPrompt, @escaping (BrowserPrompt.Choice) -> Void) -> Void

    private let worker = DispatchQueue(label: "samantha.browser")
    private let port: BrowserPort
    private let now: @Sendable () -> TimeInterval
    private var permit: ActionPermit?
    private var proposal: (UUID, String, String, TimeInterval)?
    private var onReject: ((BrowserDiagnostic) -> Void)?
    private var callback: ((Result) -> Void)?
    private var waiters: [() -> Void] = []
    private var stopping = false
    private(set) var locked = false
    var busy: Bool { permit != nil }

    init(port: BrowserPort, now: @escaping @Sendable () -> TimeInterval = {
        ProcessInfo.processInfo.systemUptime
    }) {
        self.port = port
        self.now = now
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
                    let token = UUID()
                    self.proposal = (token, snapshot.snapshotID, ref, deadline)
                    self.callback?(.proposed(token, target.name))
                }
            }
        }
    }

    func confirm(_ token: UUID) {
        guard let gate = permit, !stopping, let (key, id, ref, expiry) = proposal,
              token == key else { return }
        proposal = nil
        worker.async { [port, now] in
            func current() -> Bool { !gate.isCancelled && now() < expiry }
            func check() -> BrowserValidation {
                port.validate(snapshotID: id, targetRef: ref, deadline: expiry)
            }
            var result = Result.rejected
            var failure = BrowserDiagnostic(stage: .deadline, reason: .expired)
            let validation = current() ? check() : nil
            if let validation {
                let stage: BrowserStage
                let reason: BrowserReason
                switch validation {
                case .ready: stage = .pressNotSent; reason = .notSent
                case .expanded: stage = .validateExpanded; reason = .expanded
                case .stale: stage = .validateStale; reason = .stale
                case .denied: stage = .validateDenied; reason = .denied
                case .unavailable: stage = .validateUnavailable; reason = .unavailable
                }
                failure = BrowserDiagnostic(stage: stage, reason: port.lastFailure ?? reason)
            }
            if validation == .ready, current() {
                let attempt = port.press(snapshotID: id, targetRef: ref) {
                    gate.claim(before: expiry, now: now)
                }
                if case .attempted(let ack) = attempt {
                    result = .unknown
                    if ack && gate.sent && current() {
                        if case .expanded = check(), current() { result = .verified }
                    }
                } else if gate.sent { result = .unknown }
                else { failure = BrowserDiagnostic(stage: .pressNotSent, reason: port.lastFailure ?? .notSent) }
            }
            let diagnostic = failure
            let outcome = result
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                self.finish(outcome, expiry, diagnostic)
            }
        }
    }

    @discardableResult
    func stop(onExit: (() -> Void)? = nil) -> Bool {
        guard let permit else { onExit?(); return false }
        let sent = permit.cancel()
        if sent { locked = true }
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
                let inTime = self.now() < expiry
                let outcome = inTime ? result : late
                if case .unknown = outcome { self.locked = true }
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
