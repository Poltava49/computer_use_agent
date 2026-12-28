import Foundation

// Owned by the same serial worker as SystemUIAXSource and its retained frames.
struct SystemUIObservationPublisher {
    private(set) var generation: Int

    init?(generation: Int = 0) {
        guard generation >= 0, generation <= 9007199254740991 else { return nil }
        self.generation = generation
    }

    mutating func advanceForAuthorization() {
        generation += 1
    }

    mutating func advanceForRevocation() {
        generation += 1
    }

    func make(ui: UIObservation, contextRef: String, capturedAt: TimeInterval,
              expiresAt: TimeInterval, now: () -> TimeInterval,
              deadline: TimeInterval) -> SystemUIObservation? {
        guard let observation = SystemUIObservation(ui: ui, contextRef: contextRef,
                                                    generation: generation,
                                                    capturedAt: capturedAt,
                                                    expiresAt: expiresAt),
              now() < observation.expiresAt, now() < deadline else { return nil }
        return observation
    }
}
