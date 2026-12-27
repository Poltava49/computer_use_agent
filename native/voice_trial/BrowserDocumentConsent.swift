import Foundation

/// Owns metadata consent work; a late native read cannot authorize a new attempt.
@MainActor
final class BrowserDocumentConsent {
    private let queue = DispatchQueue(label: "samantha.document")
    private let source: BrowserDocumentAuthorizer
    private let now: @Sendable () -> TimeInterval
    private var current: UUID?
    private var generation = 0
    private var deadline: TimeInterval = 0
    private var offered: BrowserDocumentOffer?
    private var authorizing = false
    private var pending = 0
    private var ready: (() -> Void)?
    private var failure: (() -> Void)?
    var busy: Bool { current != nil || pending != 0 }

    init(source: BrowserDocumentAuthorizer,
         now: @escaping @Sendable () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.source = source
        self.now = now
    }

    func begin(generation: Int, deadline: TimeInterval,
               onOffer: @escaping (BrowserDocumentOffer) -> Void,
               onReady: @escaping () -> Void, onFailure: @escaping () -> Void) {
        guard !busy, deadline.isFinite, now() < deadline else { onFailure(); return }
        let id = UUID()
        current = id
        self.generation = generation
        self.deadline = deadline
        ready = onReady
        failure = onFailure
        pending += 1
        queue.async { [source, now] in
            let offer = now() < deadline ? source.prepareDocument(deadline: deadline) : nil
            DispatchQueue.main.async {
                self.pending -= 1
                guard self.current == id else { return }
                guard self.now() < deadline, let offer else { self.fail(); return }
                self.offered = offer
                onOffer(offer)
            }
        }
    }

    func authorize(token: UUID, generation: Int) {
        guard let id = current, generation == self.generation, !authorizing,
              let offered, offered.token == token else { return }
        guard now() < deadline else { fail(); return }
        authorizing = true
        self.offered = nil
        pending += 1
        let deadline = self.deadline
        queue.async { [source, now] in
            let allowed = now() < deadline && source.authorizeDocument(token: token, deadline: deadline)
            DispatchQueue.main.async {
                self.pending -= 1
                guard self.current == id else { return }
                guard allowed, self.now() < deadline else { self.fail(); return }
                let ready = self.ready
                self.ready = nil
                self.failure = nil
                ready?()
            }
        }
    }

    func stop(onIdle: (() -> Void)? = nil) {
        current = nil
        offered = nil
        authorizing = false
        ready = nil
        failure = nil
        deadline = 0
        pending += 1
        queue.async { [source] in
            source.revokeDocument()
            DispatchQueue.main.async {
                self.pending -= 1
                onIdle?()
            }
        }
    }

    private func fail() {
        let failure = self.failure
        stop()
        failure?()
    }
}
