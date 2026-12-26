// Copyright 2026 Computer Use Agent contributors
import Foundation

/// A user's opt-in authorizes bounded listening only. No transcript is retained.
struct WakeSession {
    enum Outcome { case silence, ignored, confirmed, stop }
    private var mode: Int?
    private var remaining = 0
    private var idle = false

    var enabled: Bool { mode != nil }
    var mayReplay: Bool { !enabled }
    var canRotate: Bool { enabled && idle }

    mutating func begin(mode: Int) -> Bool {
        guard mode > 0, !enabled else { return false }
        self.mode = mode
        remaining = 19
        return true
    }

    mutating func listening() { idle = enabled }

    mutating func partial(_ text: String) -> Bool {
        guard enabled, !text.isEmpty else { return false }
        idle = false
        let phrase = text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let wake = "саманта"
        guard phrase.hasPrefix(wake), phrase.unicodeScalars.count <= 256 else { return false }
        guard let next = phrase.dropFirst(wake.count).first else { return true }
        return next == "," || next.isWhitespace
    }

    func accepts(_ text: String) -> Bool {
        enabled && TrialPlan.request(text) != nil
    }

    mutating func advance(_ outcome: Outcome, mode: Int, available: Bool) -> Bool {
        guard available, self.mode == mode, remaining > 0, outcome != .stop,
              outcome != .silence || canRotate else {
            self = WakeSession()
            return false
        }
        remaining -= 1
        idle = false
        return true
    }
}
