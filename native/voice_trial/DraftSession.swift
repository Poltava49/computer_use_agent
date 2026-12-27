// Copyright 2026 Computer Use Agent contributors
import Foundation

/// One retained field and one approval. The caller serializes access on the UI thread.
final class DraftSession {
    enum Result {
        case verified, alreadySet, rejected, unknown, cancelledUnknown
    }

    let baseline: String
    private let revision: Int
    private let generation: Int
    private let deadline: TimeInterval
    private let window: AnyObject
    private let field: AnyObject
    private var proposal: (token: UUID, text: String, expires: TimeInterval)?
    private var consumed = false
    private var cancelled = false

    init?(generation: Int, deadline: TimeInterval, window: AnyObject, field: AnyObject,
          baseline: String, revision: Int) {
        guard deadline.isFinite, DraftPlan.validText(baseline) else { return nil }
        self.generation = generation
        self.deadline = deadline
        self.window = window
        self.field = field
        self.baseline = baseline
        self.revision = revision
    }

    func propose(_ text: String, now: TimeInterval) -> UUID? {
        guard !consumed, proposal == nil, !cancelled, now.isFinite, now < deadline,
              DraftPlan.validText(text) else { return nil }
        let token = UUID()
        proposal = (token, text, min(deadline, now + 10))
        return token
    }

    func cancel() {
        cancelled = true
        proposal = nil
    }

    func confirm(_ token: UUID, generation: Int, window: AnyObject, field: AnyObject,
                 revision: Int, now: () -> TimeInterval, read: () -> String?,
                 write: (String) -> Void) -> Result {
        guard let plan = proposal, plan.token == token, !consumed else { return .rejected }
        // Consume before calling any port, even the clock, to prevent reentry.
        consumed = true
        proposal = nil
        guard generation == self.generation, window === self.window, field === self.field,
              revision == self.revision, now() < plan.expires, !cancelled,
              let current = read(), current.utf8.elementsEqual(baseline.utf8),
              now() < plan.expires, !cancelled else { return .rejected }
        if baseline.utf8.elementsEqual(plan.text.utf8) { return .alreadySet }

        write(plan.text)
        let actual = read()
        let time = now()
        if cancelled { return .cancelledUnknown }
        guard time < plan.expires, let actual,
              actual.utf8.elementsEqual(plan.text.utf8) else { return .unknown }
        return .verified
    }
}
