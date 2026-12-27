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
               result: @escaping (Result) -> Void) {
        guard !busy, !locked, now() < deadline else { result(.rejected); return }
        let gate = ActionPermit()
        permit = gate
        callback = result
        worker.async { [port, now] in
            let snapshot = !gate.isCancelled && now() < deadline ? port.observe(deadline: deadline) : nil
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                guard let snapshot, self.now() < deadline else { self.finish(.rejected, deadline); return }
                if BrowserPrompt.ambiguous(snapshot) { self.finish(.clarify, deadline); return }
                guard let prompt = BrowserPrompt(request, snapshot) else {
                    self.finish(.rejected, deadline)
                    return
                }
                var consumed = false
                select(prompt) { [weak self] choice in
                    guard let self, self.permit === gate, !self.stopping, !consumed else { return }
                    consumed = true
                    guard self.now() < deadline else { self.finish(.rejected, deadline); return }
                    guard case .press(let ref) = choice,
                          let target = snapshot.targets.first(where: { $0.ref == ref && !$0.expanded }) else {
                        self.finish(choice == .clarify ? .clarify : .rejected, deadline)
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
            if current(), case .ready = check(), current() {
                let attempt = port.press(snapshotID: id, targetRef: ref) {
                    gate.claim(before: expiry, now: now)
                }
                if case .attempted(let ack) = attempt {
                    result = .unknown
                    if ack && gate.sent && current() {
                        if case .expanded = check(), current() { result = .verified }
                    }
                } else if gate.sent { result = .unknown }
            }
            let outcome = result
            DispatchQueue.main.async {
                guard self.permit === gate, !self.stopping else { return }
                self.finish(outcome, expiry)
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
        if !stopping { finish(.rejected, 0) }
        return sent
    }

    private func finish(_ result: Result, _ expiry: TimeInterval) {
        stopping = true
        proposal = nil
        worker.async { [port] in
            port.clear()
            DispatchQueue.main.async {
                let late: Result = self.permit?.sent == true ? .unknown : .rejected
                let outcome = self.now() < expiry ? result : late
                if case .unknown = outcome { self.locked = true }
                let callback = self.callback
                let waiters = self.waiters
                self.callback = nil
                self.waiters = []
                self.permit = nil
                self.stopping = false
                callback?(outcome)
                for waiter in waiters { waiter() }
            }
        }
    }
}
