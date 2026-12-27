// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct SystemUIBoundaryChecks {
    static func main() {
        guard CommandLine.arguments.count == 2 else { exit(2) }
        switch CommandLine.arguments[1] {
        case "red_protected_search": protectedSearch()
        case "red_scroll_reparent_verify": scrollReparent()
        case "red_fresh_claim_expiry": freshClaim()
        default: exit(2)
        }
    }

    static func protectedSearch() {
        var reads = 0
        let result = SystemUIBoundary.text(role: "AXTextField", subrole: "AXSearchField",
            protection: true, metadataValid: true, settable: true,
            readValue: { reads += 1; return "synthetic protected content" })
        let passed = reads == 0 && result.value == nil && !result.writable && result.protected
        print("red_protected_search reads=\(reads) writable=\(result.writable) protected=\(result.protected) expected=no_read_no_write")
        exit(passed ? 0 : 1)
    }

    static func scrollReparent() {
        let original = SystemUIBoundary.ScrollFacts(isScroll: true,
            originalAreaIsScroll: true, originalMember: true, freshAreaSame: true,
            freshAreaIsScroll: true, freshGoalSame: true, freshMember: true)
        guard SystemUIBoundary.scrollAllowed(original, phase: .prepare) else {
            print("control failed: original direct member")
            exit(2)
        }
        let reparented = SystemUIBoundary.ScrollFacts(isScroll: true,
            originalAreaIsScroll: true, originalMember: true, freshAreaSame: true,
            freshAreaIsScroll: true, freshGoalSame: true, freshMember: false)
        // Visibility alone must not replace the required fresh direct membership.
        let allowed = SystemUIBoundary.scrollAllowed(reparented, phase: .verify)
        print("red_scroll_reparent_verify same_retained_goal=true visible=true fresh_member=false allowed=\(allowed) expected=false")
        exit(allowed ? 1 : 0)
    }

    static func freshClaim() {
        let permit = ActionPermit()
        let bounds = SystemUIBoundary.SendBounds(caller: 110, lease: 109, grant: 108,
                                                capturedAt: 100, expiresAt: 102)
        SystemUIBoundary.configureClaim(permit, bounds: bounds)
        var clockCalls = 0
        let claimed = permit.claim(before: bounds.caller, now: {
            clockCalls += 1
            return 102
        })
        guard clockCalls == 1 else { print("control failed: clock not inside claim"); exit(2) }
        let sent = claimed ? 1 : 0
        print("red_fresh_claim_expiry claim_time=102 fresh_expiry=102 caller=110 sends=\(sent) expected=0")
        exit(claimed ? 1 : 0)
    }
}
