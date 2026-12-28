import Foundation

/// A pause only belongs to the most recent partial result.
struct TrialPause {
    private var current: UUID?
    private var due: TimeInterval = 0

    private(set) var delay: TimeInterval = 1.5

    static func isEmpty(_ text: String) -> Bool {
        text.trimmingCharacters(in: .controlCharacters.union(.whitespacesAndNewlines)).isEmpty
    }

    mutating func armPartial(now: TimeInterval, partial: String) -> UUID? {
        guard !Self.isEmpty(partial) else { return nil }
        return arm(now: now, partial: partial)
    }

    mutating func arm(now: TimeInterval, partial: String = "") -> UUID {
        let word = partial.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        delay = ["саманта", "саманта,", "саманта.", "саманта:"].contains(word) ? 5 : 1.5
        let token = UUID()
        current = token
        due = now + delay
        return token
    }

    mutating func consume(_ token: UUID, now: TimeInterval) -> Bool {
        guard current == token, now >= due else { return false }
        clear()
        return true
    }

    func matches(_ token: UUID) -> Bool { current == token }

    mutating func clear() {
        current = nil
    }
}
