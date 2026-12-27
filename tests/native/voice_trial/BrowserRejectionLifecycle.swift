// Copyright 2026 Computer Use Agent contributors
import Foundation

// Each worker method runs on BrowserAction's serial queue. Read counters only
// after the final callback or stop completion. Configure each scenario before begin.
private final class DiagnosticPort: BrowserPort, @unchecked Sendable {
    let ref = UUID().uuidString
    var checks = 0
    var presses = 0
    var observed = 0
    var noSnapshot = false
    var alreadyExpanded = false
    var validation: BrowserValidation = .ready
    var refusePress = false
    var ack = true
    var reason: BrowserReason?
    var lastFailure: BrowserReason?
    var onClear: (@Sendable () -> Void)?
    var onPress: (@Sendable () -> Void)?

    func observe(deadline: TimeInterval) -> BrowserObservation? {
        observed += 1
        lastFailure = noSnapshot ? reason : nil
        if noSnapshot { return nil }
        let target = BrowserTarget(ref: ref, name: "Private document", expanded: alreadyExpanded)!
        return BrowserObservation(snapshotID: UUID().uuidString, targets: [target])
    }

    func validate(snapshotID: String, targetRef: String, deadline: TimeInterval) -> BrowserValidation {
        precondition(targetRef == ref)
        checks += 1
        lastFailure = validation == .ready ? nil : reason
        return presses > 0 ? .expanded : validation
    }

    func press(snapshotID: String, targetRef: String, claim: @Sendable () -> Bool) -> BrowserPressAttempt {
        precondition(targetRef == ref && checks == 1)
        if refusePress { lastFailure = reason; return .notSent }
        precondition(claim())
        presses += 1
        onPress?()
        return .attempted(ack: ack)
    }

    func clear() {
        lastFailure = nil
        onClear?()
    }
}

private final class DiagnosticSource: BrowserSource, @unchecked Sendable {
    var lastFailure: BrowserReason?
    var failing = true
    var expandsDuringPress = false
    var reads = 0
    var checks = 0
    let ref = UUID().uuidString

    func read(deadline: TimeInterval) -> [BrowserTarget]? {
        reads += 1
        lastFailure = failing ? BrowserReason(rawValue: "document_mismatch")! : nil
        return failing ? nil : [BrowserTarget(ref: ref, name: "local", expanded: false)!]
    }

    func current(targetRef: String, deadline: TimeInterval) -> BrowserTarget? {
        checks += 1
        if expandsDuringPress {
            lastFailure = nil
            return BrowserTarget(ref: ref, name: "local", expanded: checks == 2)
        }
        lastFailure = BrowserReason(rawValue: "context_changed")!
        return nil
    }

    func press(targetRef: String) -> Bool { fatalError("unexpected send") }
    func clear() { lastFailure = nil }
}

private final class TestClock: @unchecked Sendable {
    private let lock = NSLock()
    private var value = 1.0
    func now() -> TimeInterval { lock.withLock { value } }
    func expire() { lock.withLock { value = 31 } }
}

@MainActor
enum BrowserRejectionLifecycle {
    private static func run(_ port: any BrowserPort, expected: [String],
                            request: String = "Private request",
                            choice: BrowserPrompt.Choice? = nil,
                            clock: TestClock = TestClock(), compatibility: Bool = false) async {
        let action = BrowserAction(port: port, now: { clock.now() })
        var events = [String]()
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            let select: BrowserAction.Select = { _, reply in
                reply(choice ?? .rejected)
                reply(.rejected)
            }
            let result: (BrowserAction.Result) -> Void = { outcome in
                switch outcome {
                case .proposed(let token, _):
                    events.append("proposed")
                    action.confirm(UUID())
                    action.confirm(token)
                    action.confirm(token)
                    return
                case .clarify: events.append("clarify")
                case .rejected: events.append("rejected")
                case .verified: events.append("verified")
                case .unknown: events.append("unknown")
                }
                done.resume()
            }
            if compatibility {
                action.begin(request, deadline: 31, select: select, result: result)
            } else {
                action.begin(request, deadline: 31, select: select, onReject: {
                    let pair = $0.stage.rawValue + "/" + $0.reason.rawValue
                    precondition(expected.contains(pair))
                    let fields = pair.split(separator: "/")
                    precondition($0.line(attempt: 47) ==
                        "event=browser_rejected attempt=47 stage=\(fields[0]) reason=\(fields[1])")
                    precondition(!$0.message.isEmpty && !$0.message.contains("Private")
                                 && !$0.message.contains("file:") && !$0.message.contains("UUID"))
                    events.append(pair)
                }, result: result)
            }
        }
        precondition(events == expected, "Expected \(expected), received \(events)")
        precondition(!action.busy)
        if events.last == "unknown" {
            precondition(action.locked)
            var locked = [String]()
            action.begin(request, deadline: 40, select: { _, _ in fatalError() }, onReject: {
                locked.append($0.stage.rawValue + "/" + $0.reason.rawValue)
            }) { result in
                guard case .rejected = result else { fatalError() }
                locked.append("rejected")
            }
            precondition(locked == ["begin/locked", "rejected"])
        }
    }

    private static func cancellation() async {
        let port = DiagnosticPort()
        let action = BrowserAction(port: port, now: { 1 })
        var previous: ((BrowserPrompt.Choice) -> Void)?
        var other = [String]()
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            action.begin("first", deadline: 31, select: { _, choose in
                previous = choose
                action.begin("second", deadline: 31, select: { _, _ in fatalError() }, onReject: {
                    other.append($0.stage.rawValue + "/" + $0.reason.rawValue)
                }) { outcome in
                    guard case .rejected = outcome else { fatalError() }
                    other.append("rejected")
                }
                precondition(!action.stop { done.resume() })
                choose(.rejected)
            }, onReject: { _ in fatalError("cancelled rejection") }) { _ in fatalError() }
        }
        precondition(other == ["begin/busy", "rejected"])
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            action.begin("third", deadline: 31, select: { _, reply in
                previous?(.rejected)
                reply(.clarify)
            }, onReject: { _ in fatalError("stale rejection") }) { outcome in
                guard case .clarify = outcome else { fatalError() }
                done.resume()
            }
        }
        precondition(port.observed == 2 && port.presses == 0)
    }

    // Stop while the serial worker is clearing the port, before main-actor delivery.
    private static func timerFirst(sent: Bool) async {
        let port = DiagnosticPort()
        let clock = TestClock()
        let action = BrowserAction(port: port, now: { clock.now() })
        let release = DispatchSemaphore(value: 0)
        await withCheckedContinuation { (done: CheckedContinuation<Void, Never>) in
            port.onClear = {
                DispatchQueue.main.async {
                    clock.expire()
                    precondition(action.stop { done.resume() } == sent)
                    release.signal()
                }
                release.wait()
            }
            action.begin("private", deadline: 31, select: { _, choose in
                choose(sent ? .press(port.ref) : .rejected)
            }, onReject: { _ in fatalError("timer already won") }) { result in
                guard case .proposed(let token, _) = result else { fatalError("late result") }
                action.confirm(token)
            }
        }
        port.onClear = nil
        precondition(action.locked == sent && !action.busy)
        precondition(port.presses == (sent ? 1 : 0))
    }

    private static func sourceFailures() async {
        let source = DiagnosticSource()
        let bridge = BrowserObservationPort(source: source, now: { 1 })
        await run(bridge, expected: ["observe/document_mismatch", "rejected"])
        source.failing = false
        await run(bridge, expected: ["select/selection_rejected", "rejected"])
        await run(bridge, expected: ["proposed", "validate_stale/context_changed", "rejected"],
                  choice: .press(source.ref))
        precondition(source.reads == 3 && source.checks == 1)

        let changed = DiagnosticSource()
        changed.failing = false
        changed.expandsDuringPress = true
        let live = BrowserObservationPort(source: changed, now: { 1 })
        await run(live, expected: ["proposed", "press_not_sent/expanded", "rejected"],
                  choice: .press(changed.ref))
        precondition(changed.reads == 1 && changed.checks == 2)

        let port = DiagnosticPort()
        port.noSnapshot = true
        for reason in ["access_denied", "safari_inactive", "window_unavailable", "document_mismatch",
                       "tree_or_ax_read_failed", "no_targets", "target_limit", "context_changed",
                       "target_changed"] {
            port.reason = BrowserReason(rawValue: reason)!
            await run(port, expected: ["observe/" + reason, "rejected"])
            precondition(port.lastFailure == nil)
        }
        port.reason = nil
        await run(port, expected: ["observe/observation_failed", "rejected"])
        precondition(port.observed == 10 && port.checks == 0 && port.presses == 0)
    }

    static func check() async {
        await sourceFailures()
        await cancellation()
        await timerFirst(sent: false)
        await timerFirst(sent: true)
        let port = DiagnosticPort()
        await run(port, expected: ["rejected"], compatibility: true)
        await run(port, expected: ["input/invalid_input", "rejected"], request: "")
        await run(port, expected: ["select/invalid_target", "rejected"], choice: .press(UUID().uuidString))
        port.alreadyExpanded = true
        await run(port, expected: ["select/already_expanded", "rejected"], choice: .press(port.ref))
        precondition(port.checks == 0 && port.presses == 0)

        for (verdict, code) in [(BrowserValidation.expanded, "expanded"), (.unavailable, "unavailable")] {
            let refused = DiagnosticPort()
            refused.validation = verdict
            await run(refused, expected: ["proposed", "validate_" + code + "/" + code, "rejected"],
                      choice: .press(refused.ref))
            precondition(refused.checks == 1 && refused.presses == 0)
        }

        for reason in ["not_sent", "target_changed"] {
            let refused = DiagnosticPort()
            refused.refusePress = true
            if reason != "not_sent" { refused.reason = BrowserReason(rawValue: reason)! }
            await run(refused, expected: ["proposed", "press_not_sent/" + reason, "rejected"],
                      choice: .press(refused.ref))
            precondition(refused.checks == 1 && refused.presses == 0)
        }

        for expiredAtStart in [true, false] {
            let deadline = TestClock()
            let late = DiagnosticPort()
            if expiredAtStart { deadline.expire() }
            late.onClear = { deadline.expire() }
            await run(late, expected: ["deadline/expired", "rejected"], clock: deadline)
            precondition(late.observed == (expiredAtStart ? 0 : 1) && late.presses == 0)
        }

        for (ack, late) in [(true, false), (false, false), (true, true)] {
            let allowed = DiagnosticPort()
            let clock = TestClock()
            allowed.ack = ack
            if late { allowed.onPress = { clock.expire() } }
            let success = ack && !late
            await run(allowed, expected: ["proposed", success ? "verified" : "unknown"],
                      choice: .press(allowed.ref), clock: clock)
            precondition(allowed.presses == 1 && allowed.checks == (success ? 2 : 1))
        }
    }
}
