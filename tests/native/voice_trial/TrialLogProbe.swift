import Foundation

// Emits synthetic events through the production adapter without AppKit or audio.
@main
struct TrialLogProbe {
    static func main() {
        let error = NSError(
            domain: "trial-probe-private-domain",
            code: 12347,
            userInfo: [NSLocalizedDescriptionKey: "trial-probe-private-description"]
        )
        TrialLog.record(.appStarted)
        TrialLog.record(.started, attempt: 9)
        TrialLog.record(.speechFailed, attempt: 9, code: error.code)
    }
}
