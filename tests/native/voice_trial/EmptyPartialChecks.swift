// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct EmptyPartialChecks {
    static func testEmptyPartialDoesNotArm() {
        let empty = ["", " ", "\t\n", "\u{00a0}", "\u{0001}", " \u{0000}\t",
                     String(repeating: " ", count: 256)]
        for text in empty {
            var pause = TrialPause()
            if let token = pause.armPartial(now: 0, partial: text) {
                let elapsed = pause.consume(token, now: 1.5)
                print("testEmptyPartialDoesNotArm failed: unexpected timer, consumed at 1.5s = \(elapsed)")
                exit(1)
            }
        }

        for (text, due) in [("Саманта", 5.0), ("Саманта открой", 1.5)] {
            var pause = TrialPause()
            guard let token = pause.armPartial(now: 0, partial: text) else {
                preconditionFailure("Missing timer for non-empty speech")
            }
            for blank in empty {
                precondition(pause.armPartial(now: 1, partial: blank) == nil)
                precondition(pause.delay == due)
            }
            precondition(!pause.consume(token, now: due - 0.001))
            precondition(pause.consume(token, now: due))
            precondition(!pause.consume(token, now: due + 1))
        }
    }

    static func main() {
        testEmptyPartialDoesNotArm()
    }
}
