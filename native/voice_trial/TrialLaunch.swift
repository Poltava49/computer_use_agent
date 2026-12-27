import Foundation

/// Tracks the active generation and one system handoff.
struct TrialLaunch {
    private(set) var generation = 0
    private(set) var deadline: TimeInterval?
    private(set) var sent = false
    private(set) var locked = false

    mutating func begin(now: TimeInterval) {
        guard deadline == nil, !locked else { return }
        generation += 1
        deadline = now + 30
    }

    func active(_ expected: Int, now: TimeInterval) -> Bool {
        guard generation == expected, let deadline else { return false }
        return now < deadline
    }

    mutating func submit(generation expected: Int, now: TimeInterval) -> Bool {
        guard active(expected, now: now), !sent, !locked else { return false }
        sent = true
        return true
    }

    mutating func end(systemAcknowledged: Bool) {
        if sent && !systemAcknowledged { locked = true }
        sent = false
        deadline = nil
        generation += 1
    }
}
