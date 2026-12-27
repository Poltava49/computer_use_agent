import Foundation

/// A recording is available only between the pause and the first final result.
struct TrialRetry<Recording> {
    private var recording: Recording?

    mutating func paused(_ value: Recording?) {
        recording = value
    }

    mutating func take(allowed: Bool) -> Recording? {
        defer { recording = nil }
        return allowed ? recording : nil
    }

    mutating func clear() {
        recording = nil
    }
}
