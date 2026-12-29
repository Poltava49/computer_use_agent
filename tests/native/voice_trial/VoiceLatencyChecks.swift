// Copyright 2026 Computer Use Agent contributors
import Foundation

@MainActor
private final class Clock {
    var values: [TimeInterval]
    var reads = 0
    init(_ values: [TimeInterval]) { self.values = values }
    func now() -> TimeInterval {
        precondition(reads < values.count, "Unexpected telemetry clock read")
        defer { reads += 1 }
        return values[reads]
    }
}

@main
@MainActor
struct VoiceLatencyChecks {
    private static func check(_ actual: VoiceLatencyEvidence?, attempt: Int = 1,
                              wall: Int?, human: Int?, machine: Int?) {
        precondition(actual == VoiceLatencyEvidence(attempt: attempt,
            asrFinalToProposalMs: wall, windowConsentMs: human, machineMs: machine))
    }

    private static func complete(_ values: [TimeInterval]) -> VoiceLatencyEvidence? {
        let clock = Clock(values)
        let probe = VoiceLatencyProbe(now: { clock.now() })
        let token = probe.begin(attempt: 1)
        precondition(clock.reads == 0)
        probe.finalReceived(generation: token)
        probe.consentShown(generation: token)
        probe.consentReplied(generation: token)
        let result = probe.firstProposal(generation: token)
        return result
    }

    static func main() {
        check(complete([0, 0.0002, 0.0008, 1.0014]), wall: 1001, human: 0, machine: 1000)
        check(complete([1, 1, 1, 1]), wall: 0, human: 0, machine: 0)
        check(complete([0, 1, 2, 60]), wall: 60000, human: 1000, machine: 59000)
        check(complete([0, 1, 2, 60.001]), wall: nil, human: nil, machine: nil)
        for bad in [TimeInterval.nan, .infinity, -.infinity, -1,
                    TimeInterval.greatestFiniteMagnitude] {
            check(complete([0, 1, 2, bad]), wall: nil, human: nil, machine: nil)
        }
        check(complete([5, 6, 4, 7]), wall: nil, human: nil, machine: nil)
        check(complete([-1, 1, 2, 3]), wall: nil, human: nil, machine: nil)

        // Unknown human is not zero, even when wall is measured.
        do {
            let clock = Clock([0, 1])
            let probe = VoiceLatencyProbe(now: { clock.now() })
            let token = probe.begin(attempt: 1)
            probe.finalReceived(generation: token)
            check(probe.firstProposal(generation: token), wall: 1000, human: nil, machine: nil)
            let reads = clock.reads
            probe.finalReceived(generation: token)
            probe.consentShown(generation: token)
            probe.consentReplied(generation: token)
            precondition(probe.firstProposal(generation: token) == nil)
            probe.invalidate()
            precondition(clock.reads == reads)
        }
        // Missing final and incomplete consent must never invent a wall interval.
        do {
            let clock = Clock([1])
            let probe = VoiceLatencyProbe(now: { clock.now() })
            let token = probe.begin(attempt: 1)
            check(probe.firstProposal(generation: token), wall: nil, human: nil, machine: nil)
        }
        // begin/invalidate/stale generations do not consume telemetry time.
        do {
            let clock = Clock([10, 11])
            let probe = VoiceLatencyProbe(now: { clock.now() })
            let old = probe.begin(attempt: 1)
            probe.invalidate()
            let current = probe.begin(attempt: 2)
            probe.finalReceived(generation: old)
            probe.consentShown(generation: old)
            probe.consentReplied(generation: old)
            precondition(probe.firstProposal(generation: old) == nil)
            precondition(clock.reads == 0)
            probe.finalReceived(generation: current)
            probe.finalReceived(generation: current)
            precondition(clock.reads == 1)
            check(probe.firstProposal(generation: current), attempt: 2,
                  wall: 1000, human: nil, machine: nil)
        }
        for attempt in [0, -1, 2147483648, Int.max] {
            let clock = Clock([])
            let probe = VoiceLatencyProbe(now: { clock.now() })
            let token = probe.begin(attempt: attempt)
            probe.finalReceived(generation: token)
            probe.consentShown(generation: token)
            probe.consentReplied(generation: token)
            precondition(probe.firstProposal(generation: token) == nil)
            precondition(clock.reads == 0)
        }
        // Incomplete, reversed or second consent is unknown, never silently zero.
        for mode in 0...3 {
            var value: TimeInterval = 0
            let probe = VoiceLatencyProbe(now: { defer { value += 1 }; return value })
            let token = probe.begin(attempt: 1)
            probe.finalReceived(generation: token)
            if mode == 0 { probe.consentShown(generation: token) }
            if mode == 1 { probe.consentReplied(generation: token) }
            if mode == 2 {
                probe.consentReplied(generation: token)
                probe.consentShown(generation: token)
            }
            if mode == 3 {
                probe.consentShown(generation: token)
                probe.consentReplied(generation: token)
                probe.consentShown(generation: token)
                probe.consentReplied(generation: token)
            }
            let result = probe.firstProposal(generation: token)
            precondition(result?.asrFinalToProposalMs != nil)
            precondition(result?.windowConsentMs == nil && result?.machineMs == nil)
        }
        let valid = VoiceLatencyEvidence(attempt: 2147483647,
            asrFinalToProposalMs: 60000, windowConsentMs: 0, machineMs: nil)
        precondition(TrialLog.voiceLatencyLine(valid) ==
            "event=voice_latency attempt=2147483647 phase=first_proposal basis=presenter_return end_of_speech=unknown asr_final_to_proposal_ms=60000 window_consent_ms=0 machine_ms=unknown goal=not_proven")
        let invalid = VoiceLatencyEvidence(attempt: Int.min,
            asrFinalToProposalMs: -1, windowConsentMs: 60001, machineMs: Int.max)
        precondition(TrialLog.voiceLatencyLine(invalid) ==
            "event=voice_latency attempt=unknown phase=first_proposal basis=presenter_return end_of_speech=unknown asr_final_to_proposal_ms=unknown window_consent_ms=unknown machine_ms=unknown goal=not_proven")
        let mixed = VoiceLatencyEvidence(attempt: 2147483648,
            asrFinalToProposalMs: 0, windowConsentMs: -1, machineMs: 1)
        precondition(TrialLog.voiceLatencyLine(mixed) ==
            "event=voice_latency attempt=unknown phase=first_proposal basis=presenter_return end_of_speech=unknown asr_final_to_proposal_ms=0 window_consent_ms=unknown machine_ms=1 goal=not_proven")
        print("Voice latency fake clock and actual formatter checks PASS; live NOT_RUN; physical EOS/1s NOT_PROVEN")
    }
}
