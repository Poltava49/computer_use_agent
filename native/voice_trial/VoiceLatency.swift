import Foundation

struct VoiceLatencyEvidence: Equatable, Sendable {
    let attempt: Int
    let asrFinalToProposalMs: Int?
    let windowConsentMs: Int?
    let machineMs: Int?
}

@MainActor
final class VoiceLatencyProbe {
    private let now: () -> TimeInterval
    private var generation: UInt64 = 0
    private var active = false
    private var attempt = 0
    private var final: TimeInterval?
    private var shown: TimeInterval?
    private var replied: TimeInterval?
    private var last: TimeInterval?
    private var clockInvalid = false
    private var consentInvalid = false
    private var finalSeen = false
    private var shownSeen = false
    private var replySeen = false

    init(now: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.now = now
    }
    func begin(attempt: Int) -> UInt64 {
        invalidate()
        guard generation < UInt64.max else { return generation }
        generation += 1
        self.attempt = attempt
        active = (1...2147483647).contains(attempt)
        final = nil; shown = nil; replied = nil; last = nil
        clockInvalid = false; consentInvalid = false
        finalSeen = false; shownSeen = false; replySeen = false
        return generation
    }
    func invalidate() { active = false }
    private func current(_ token: UInt64) -> Bool { active && token == generation }
    private func read() -> TimeInterval? {
        let value = now()
        guard value.isFinite, value >= 0, last.map({ value >= $0 }) ?? true else {
            clockInvalid = true; return nil
        }
        last = value
        return value
    }
    func finalReceived(generation: UInt64) {
        guard current(generation), !finalSeen else { return }
        finalSeen = true; final = read()
    }
    func consentShown(generation: UInt64) {
        guard current(generation) else { return }
        guard !shownSeen else { consentInvalid = true; return }
        shownSeen = true
        if replySeen { consentInvalid = true }
        shown = read()
    }
    func consentReplied(generation: UInt64) {
        guard current(generation) else { return }
        guard !replySeen else { consentInvalid = true; return }
        replySeen = true
        if !shownSeen { consentInvalid = true }
        replied = read()
    }
    private func milliseconds(_ seconds: TimeInterval) -> Int? {
        guard seconds.isFinite, (0...60).contains(seconds) else { return nil }
        return Int(floor(seconds * 1000))
    }
    func firstProposal(generation: UInt64) -> VoiceLatencyEvidence? {
        guard current(generation) else { return nil }
        let proposal = read()
        active = false
        func evidence(_ wall: Int? = nil, _ human: Int? = nil,
                      _ machine: Int? = nil) -> VoiceLatencyEvidence {
            VoiceLatencyEvidence(attempt: attempt, asrFinalToProposalMs: wall,
                windowConsentMs: human, machineMs: machine)
        }
        guard !clockInvalid, let final, let proposal,
              let wall = milliseconds(proposal - final) else { return evidence() }
        guard !consentInvalid, let shown, let replied,
              final <= shown, shown <= replied, replied <= proposal,
              let human = milliseconds(replied - shown),
              let machine = milliseconds((proposal - final) - (replied - shown))
        else { return evidence(wall) }
        return evidence(wall, human, machine)
    }
}
