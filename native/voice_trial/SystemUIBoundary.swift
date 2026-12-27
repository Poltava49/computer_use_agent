import Foundation

// Pure native policy seam. The extraction preserves the prior decisions so that
// independent regression checks can demonstrate each defect before its repair.
enum SystemUIBoundary {
    struct TextAccess {
        let writable: Bool
        let protected: Bool
        let value: String?
    }
    static func text(role: String, subrole: String?, protection: Bool?,
                     metadataValid: Bool, settable: Bool,
                     readValue: () -> String?) -> TextAccess {
        let plain = role != "AXSecureTextField" && subrole != "AXSecureTextField" &&
            (protection == false || subrole == "AXSearchField")
        let writable = plain && settable
        let text = writable ? readValue().flatMap { SystemUIValidation.text($0) ? $0 : nil } : nil
        return TextAccess(writable: writable && text != nil, protected: !plain, value: text)
    }
    enum Phase { case prepare, send, verify }
    struct ScrollFacts {
        let isScroll: Bool
        let originalAreaIsScroll: Bool
        let originalMember: Bool
        let freshAreaSame: Bool
        let freshAreaIsScroll: Bool
        let freshGoalSame: Bool
        let freshMember: Bool
    }
    static func scrollAllowed(_ facts: ScrollFacts, phase: Phase) -> Bool {
        guard facts.isScroll, phase != .verify else { return true }
        return facts.originalMember
    }
    struct SendBounds {
        let caller: TimeInterval
        let lease: TimeInterval
        let grant: TimeInterval
        let capturedAt: TimeInterval
        let expiresAt: TimeInterval
    }
    static func dispatchDeadline(_ bounds: SendBounds) -> TimeInterval { bounds.caller }
    static func configureClaim(_ permit: ActionPermit, bounds: SendBounds) {
        // The original dispatch did not narrow the permit's claim interval.
    }
}
