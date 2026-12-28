import Foundation

// Owned by the same serial worker as SystemUIAXSource and its retained frames.
struct SystemUIObservationPublisher {
    private static let maximum = 9007199254740991
    private(set) var generation: Int

    init?(generation: Int = 0) {
        guard generation >= 0, generation <= Self.maximum else { return nil }
        self.generation = generation
    }

    @discardableResult
    mutating func advanceForAuthorization() -> Bool {
        advance()
    }

    @discardableResult
    mutating func advanceForRevocation() -> Bool {
        advance()
    }

    private mutating func advance() -> Bool {
        guard generation < Self.maximum else { return false }
        generation += 1
        return true
    }

    mutating func make(ui: UIObservation, contextRef: String, capturedAt: TimeInterval,
                       expiresAt: TimeInterval, now: () -> TimeInterval,
                       deadline: TimeInterval) -> SystemUIObservation? {
        guard generation < Self.maximum,
              let observation = SystemUIObservation(ui: ui, contextRef: contextRef,
                                                    generation: generation + 1,
                                                    capturedAt: capturedAt,
                                                    expiresAt: expiresAt) else { return nil }
        let expiryCheck = now()
        guard expiryCheck.isFinite, expiryCheck < observation.expiresAt else { return nil }
        let deadlineCheck = now()
        guard deadline.isFinite, deadlineCheck.isFinite, deadlineCheck < deadline else { return nil }
        // Failed construction or time checks must not publish or reuse a version.
        generation = observation.generation
        return observation
    }
}
