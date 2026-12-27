import Foundation

@main
struct DraftSessionChecks {
    @MainActor
    static func main() {
        let window = NSObject(), field = NSObject()
        let nfd = "e\u{301}", nfc = "é"
        func session(_ baseline: String) -> DraftSession? {
            DraftSession(generation: 2, deadline: 30, window: window, field: field,
                         baseline: baseline, revision: 1)
        }
        let limit = String(repeating: "😀", count: 256)
        precondition(session(limit) != nil && session(limit + "x") == nil)
        precondition(session("")!.propose(limit + "x", now: 1) == nil)
        precondition(session("")!.propose(limit, now: 1) != nil)
        precondition(session("")!.propose("x", now: 30) == nil)
        let late = session("")!
        late.cancel()
        precondition(late.propose("late", now: 1) == nil)

        func scenario(_ fault: String, _ expected: DraftSession.Result,
                      show: Double = 5, click: Double = 6, text: String = "é") {
            let draft = session(nfd)!
            let token = draft.propose(text, now: show)!
            var reads = 0, writes = 0
            var time = click
            if fault == "stop" { draft.cancel() }
            func replay() {
                let result = draft.confirm(token, generation: 2, window: window, field: field,
                    revision: 1, now: { time }, read: { nfd }, write: { _ in fatalError() })
                precondition(result == .rejected)
            }
            let actual = draft.confirm(fault == "token" ? UUID() : token,
                generation: fault == "generation" ? 1 : 2,
                window: fault == "window" ? NSObject() : window,
                field: fault == "field" ? NSObject() : field,
                revision: fault == "ABA" ? 3 : 1, now: { time },
                read: {
                    reads += 1
                    if writes == 0 {
                        if fault == "cancelBefore" { draft.cancel() }
                        if fault == "expireBefore" { time = 30 }
                        if fault == "missing" { return nil }
                        if fault == "manual" { return nfc }
                        return nfd
                    }
                    if fault == "cancelRead" { draft.cancel(); return nil }
                    if fault == "lost" { return nil }
                    if fault == "normalization" { return nfd }
                    return text
                }, write: { value in
                    precondition(reads == 1 && writes == 0 && value.utf8.elementsEqual(text.utf8))
                    writes += 1
                    if fault == "reenter" { replay() }
                    if fault == "cancelWrite" { draft.cancel() }
                    if fault == "expire" { time = 30 }
                })
            precondition(actual == expected, fault)
            precondition(writes == (expected == .rejected || expected == .alreadySet ? 0 : 1))
            if expected == .verified { precondition(reads == 2) }
            if writes > 0 || expected == .alreadySet { replay() }
        }
        for fault in ["stop", "token", "generation", "window", "field", "ABA", "manual", "missing",
                      "cancelBefore", "expireBefore"] {
            scenario(fault, .rejected)
        }
        for (start, end) in [(5.0, 15.0), (25.0, 30.0)] {
            scenario("before", .verified, show: start, click: end.nextDown)
            scenario("equal", .rejected, show: start, click: end)
            scenario("after", .rejected, show: start, click: end.nextUp)
        }
        scenario("same", .alreadySet, text: nfd)
        scenario("empty", .verified, text: "")
        scenario("reenter", .verified)
        for fault in ["lost", "normalization", "expire"] { scenario(fault, .unknown) }
        for fault in ["cancelRead", "cancelWrite"] { scenario(fault, .cancelledUnknown) }
    }
}
