// Copyright 2026 Computer Use Agent contributors
import Foundation

/// This input returns at the finite-deadline guard, before AXIsProcessTrusted.
@main struct NativeGrantGuardChecks {
    static func main() {
        let source = SystemUIAXSource(now: { 1 })
        let result = source.authorizeWindowResult(UUID(), taskDeadline: 0,
                                                 deadline: .infinity)
        switch result {
        case .failure(let failure):
            precondition(failure.stage == .authorize && failure.reason == .unknown)
        case .success:
            preconditionFailure("invalid deadline cannot authorize")
        }
        print("Native grant pre-AX guard checks OK")
    }
}
