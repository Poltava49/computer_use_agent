// Copyright 2026 Computer Use Agent contributors
import Foundation
import Darwin

// Worker owns the counters until the terminal callback reaches the main actor.
private final class FixturePort: BrowserPort, @unchecked Sendable {
    let target = BrowserTarget(ref: UUID().uuidString, name: "Sensitive label", expanded: false)!
    let validation: BrowserValidation
    var checks = 0
    var presses = 0

    init(_ validation: BrowserValidation) { self.validation = validation }

    func observe(deadline: TimeInterval) -> BrowserObservation? {
        BrowserObservation(snapshotID: UUID().uuidString, targets: [target])
    }

    func validate(snapshotID: String, targetRef: String, deadline: TimeInterval) -> BrowserValidation {
        checks += 1
        return validation
    }

    func press(snapshotID: String, targetRef: String, claim: @Sendable () -> Bool) -> BrowserPressAttempt {
        presses += 1
        return .notSent
    }

    func clear() {}
}

@main
@MainActor
struct BrowserRejectionChecks {
    static func validation(_ validation: BrowserValidation) async -> [String] {
        let port = FixturePort(validation)
        let action = BrowserAction(port: port, now: { 1 })
        var events = [String]()
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            let select: BrowserAction.Select = { _, reply in reply(.press(port.target.ref)) }
            let result: (BrowserAction.Result) -> Void = { outcome in
                switch outcome {
                case .proposed(let token, _): action.confirm(token)
                case .rejected:
                    events.append("rejected")
                    done.resume()
                default: fatalError("unexpected action outcome")
                }
            }
            #if REJECTION_DIAGNOSTICS
            action.begin("Sensitive request", deadline: 31, select: select, onReject: {
                events.append($0.stage.rawValue + "/" + $0.reason.rawValue)
            }, result: result)
            #else
            action.begin("Sensitive request", deadline: 31, select: select, result: result)
            #endif
        }
        precondition(port.checks == 1 && port.presses == 0 && !action.busy)
        return events
    }

    static func main() async {
        alarm(20)
        let stale = await validation(.stale)
        let denied = await validation(.denied)
        guard stale == ["validate_stale/stale", "rejected"],
              denied == ["validate_denied/denied", "rejected"] else {
            print("FAIL: validation refusals missing distinct diagnostics. Events: stale=\(stale.count), denied=\(denied.count)")
            exit(1)
        }
        #if REJECTION_DIAGNOSTICS
        await BrowserRejectionLifecycle.check()
        #endif
        print("BrowserRejectionChecks OK")
    }
}
