// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct WakeChecks {
    static func testStandaloneWakePause() {
        var pause = TrialPause()
        for text in ["Саманта", " САМАНТА, ", "Саманта."] {
            let token = pause.arm(now: 0, partial: text)
            if pause.consume(token, now: 1.5) {
                print("testStandaloneWakePause failed: consumed at 1.5s, expected 5s")
                exit(1)
            }
            precondition(!pause.consume(token, now: 4.999))
            precondition(pause.consume(token, now: 5))
            precondition(!pause.consume(token, now: 6))
        }
        for text in ["Саманта открой", "Самантаже", "Саманта..", ""] {
            let token = pause.arm(now: 0, partial: text)
            precondition(!pause.consume(token, now: 1.499))
            precondition(pause.consume(token, now: 1.5))
        }
        let old = pause.arm(now: 0, partial: "Саманта")
        let current = pause.arm(now: 4, partial: "Саманта открой")
        precondition(!pause.consume(old, now: 5))
        precondition(pause.consume(current, now: 5.5))
    }

    static func main() {
        testStandaloneWakePause()
    }
}
