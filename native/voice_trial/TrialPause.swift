import Foundation

/// A pause only belongs to the most recent partial result.
struct TrialPause {
    private var current: UUID?
    private var due: TimeInterval = 0

    mutating func arm(now: TimeInterval) -> UUID {
        let token = UUID()
        current = token
        due = now + 1.5
        return token
    }

    mutating func consume(_ token: UUID, now: TimeInterval) -> Bool {
        guard current == token, now >= due else { return false }
        clear()
        return true
    }

    mutating func clear() {
        current = nil
    }
}
