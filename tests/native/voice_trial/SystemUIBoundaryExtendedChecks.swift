// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct SystemUIBoundaryExtendedChecks {
    static var checks = 0
    static func check(_ value: Bool, _ label: String) {
        checks += 1
        guard value else { print("FAIL \(label)"); exit(1) }
    }
    static func main() {
        textChecks()
        scrollChecks()
        claimChecks()
        print("SystemUIBoundaryExtendedChecks OK checks=\(checks)")
    }
    static func textChecks() {
        typealias Case = (String, String?, Bool?, Bool, Bool, Bool, Bool)
        let cases: [Case] = [
            ("AXTextField", "AXSearchField", true, true, true, false, true),
            ("AXSecureTextField", "AXSearchField", false, true, true, false, true),
            ("AXTextField", "AXSecureTextField", false, true, true, false, true),
            ("AXTextField", "AXSearchField", false, false, true, false, true),
            ("AXTextField", "AXSearchField", nil, false, true, false, true),
            ("AXTextField", nil, nil, true, true, false, true),
            ("AXTextField", "AXSearchField", false, true, true, true, false),
            ("AXTextField", "AXSearchField", nil, true, true, true, false),
            ("AXTextField", nil, false, true, true, true, false),
            ("AXTextField", nil, false, true, false, false, false)
        ]
        for (index, item) in cases.enumerated() {
            var reads = 0
            let result = SystemUIBoundary.text(role: item.0, subrole: item.1,
                protection: item.2, metadataValid: item.3, settable: item.4,
                readValue: { reads += 1; return "synthetic" })
            check(reads == (item.5 ? 1 : 0), "text lazy \(index)")
            check(result.writable == item.5, "text writable \(index)")
            check(result.protected == item.6, "text protected \(index)")
            check(result.value == (item.5 ? "synthetic" : nil), "text value \(index)")
        }
    }
    static func scrollChecks() {
        for phase in [SystemUIBoundary.Phase.prepare, .send, .verify] {
            for broken in -1..<6 {
                let facts = SystemUIBoundary.ScrollFacts(isScroll: true,
                    originalAreaIsScroll: broken != 0, originalMember: broken != 1,
                    freshAreaSame: broken != 2, freshAreaIsScroll: broken != 3,
                    freshGoalSame: broken != 4, freshMember: broken != 5)
                check(SystemUIBoundary.scrollAllowed(facts, phase: phase) == (broken == -1),
                      "scroll phase \(phase) broken \(broken)")
            }
            let unrelated = SystemUIBoundary.ScrollFacts(isScroll: false,
                originalAreaIsScroll: false, originalMember: false, freshAreaSame: false,
                freshAreaIsScroll: false, freshGoalSame: false, freshMember: false)
            check(SystemUIBoundary.scrollAllowed(unrelated, phase: phase), "non-scroll \(phase)")
        }
    }
    static func bounds(_ values: [Double]) -> SystemUIBoundary.SendBounds {
        SystemUIBoundary.SendBounds(caller: values[0], lease: values[1], grant: values[2],
                                    capturedAt: values[3], expiresAt: values[4])
    }
    static func claim(_ b: SystemUIBoundary.SendBounds, at instant: Double) -> Bool {
        let permit = ActionPermit()
        SystemUIBoundary.configureClaim(permit, bounds: b)
        return permit.claim(before: b.caller, now: { instant })
    }
    static func claimChecks() {
        let standard = bounds([110, 109, 108, 100, 102])
        check(SystemUIBoundary.dispatchDeadline(standard) == 102, "fresh expiry minimum")
        for (instant, expected) in [(99.999, false), (100.0, true), (101.999, true),
                                    (102.0, false), (102.001, false)] {
            check(claim(standard, at: instant) == expected, "claim boundary \(instant)")
        }
        for instant in [Double.nan, .infinity, -.infinity] {
            check(!claim(standard, at: instant), "nonfinite claim")
        }
        for index in [0, 1, 2, 4] {
            var values = [110.0, 109, 108, 100, 102]
            values[index] = 101
            let b = bounds(values)
            check(SystemUIBoundary.dispatchDeadline(b) == 101, "minimum \(index)")
            check(claim(b, at: 100.999), "before minimum \(index)")
            check(!claim(b, at: 101), "at minimum \(index)")
        }
        for index in 0..<5 {
            for bad in [Double.nan, .infinity, -.infinity] {
                var values = [110.0, 109, 108, 100, 102]
                values[index] = bad
                let b = bounds(values)
                check(SystemUIBoundary.dispatchDeadline(b).isNaN, "nonfinite bounds \(index)")
                check(!claim(b, at: 101), "nonfinite denial \(index)")
            }
        }
        check(!claim(bounds([110, 109, 108, 100, 102.001]), at: 101), "TTL exceeds 2")
        check(!claim(bounds([110, 109, 108, 100, 99]), at: 100), "expiry before capture")
        let permit = ActionPermit()
        let copy = permit
        SystemUIBoundary.configureClaim(permit, bounds: standard)
        check(permit.claim(before: 110, now: { 101 }), "one original send")
        check(!copy.claim(before: 110, now: { 101 }), "copied permit no second send")
        let cancelled = ActionPermit()
        SystemUIBoundary.configureClaim(cancelled, bounds: standard)
        _ = cancelled.cancel()
        check(!cancelled.claim(before: 110, now: { 101 }), "cancel before claim")
        let delayed = ActionPermit()
        SystemUIBoundary.configureClaim(delayed, bounds: standard)
        var instant = 101.0
        var calls = 0
        instant = 102
        check(!delayed.claim(before: 110, now: { calls += 1; return instant }), "late clock inside claim")
        check(calls == 1, "claim clock executed once")
        let humanPause = ActionPermit()
        let fresh = bounds([1005, 2000, 2000, 1000, 1002])
        SystemUIBoundary.configureClaim(humanPause, bounds: fresh)
        check(humanPause.claim(before: 1005, now: { 1001 }), "fresh send after human pause")
        let narrowed = ActionPermit()
        SystemUIBoundary.configureClaim(narrowed, bounds: bounds([110, 109, 108, 100, 101]))
        SystemUIBoundary.configureClaim(narrowed, bounds: standard)
        check(!narrowed.claim(before: 110, now: { 101 }), "restriction cannot extend")
    }
}
