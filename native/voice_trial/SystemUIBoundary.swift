import Foundation

// Native policy is shared by the retained AX adapter and isolated regression checks.
enum SystemUIBoundary {
    static func fallbackState(actions: Set<String>, enabled: Bool,
                              visible: Bool?, focused: Bool?) -> SystemUIState? {
        let press = actions.contains("AXPress")
        return SystemUIState(enabled: enabled, visible: visible, focused: focused,
                             payload: press ? .pressable : .other,
                             support: press ? [.press] : [])
    }
    static func sameRole(_ original: String, _ fresh: String) -> Bool {
        original == fresh
    }
    struct TextAccess {
        let writable: Bool
        let protected: Bool
        let value: String?
    }
    static func text(role: String, subrole: String?, protection: Bool?,
                     metadataValid: Bool, settable: Bool,
                     readValue: () -> String?) -> TextAccess {
        let plain = metadataValid && protection != true &&
            role != "AXSecureTextField" && subrole != "AXSecureTextField" &&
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
        guard facts.isScroll else { return true }
        return facts.originalAreaIsScroll && facts.originalMember &&
            facts.freshAreaSame && facts.freshAreaIsScroll &&
            facts.freshGoalSame && facts.freshMember
    }
    struct SendBounds {
        let caller: TimeInterval
        let lease: TimeInterval
        let grant: TimeInterval
        let capturedAt: TimeInterval
        let expiresAt: TimeInterval
    }
    static func dispatchDeadline(_ bounds: SendBounds) -> TimeInterval {
        guard [bounds.caller, bounds.lease, bounds.grant, bounds.capturedAt, bounds.expiresAt]
            .allSatisfy({ $0.isFinite }), bounds.capturedAt <= bounds.expiresAt,
            bounds.expiresAt <= bounds.capturedAt + 2 else { return .nan }
        return min(bounds.caller, bounds.lease, bounds.grant, bounds.expiresAt)
    }
    static func configureClaim(_ permit: ActionPermit, bounds: SendBounds) {
        permit.restrictClaim(lower: bounds.capturedAt, upper: dispatchDeadline(bounds))
    }
}
