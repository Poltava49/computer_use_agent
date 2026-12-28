// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct WakeSessionChecks {
    static func main() {
        var wake = WakeSession()
        precondition(wake.mayReplay && !wake.canRotate)
        precondition(!wake.begin(mode: 0) && !wake.begin(mode: -1))
        precondition(!wake.accepts("Саманта, сверни Safari"))
        precondition(wake.begin(mode: 3) && !wake.mayReplay)
        precondition(!wake.begin(mode: 2))
        precondition(!wake.canRotate)
        wake.listening()
        precondition(!wake.partial("") && wake.canRotate)
        precondition(wake.partial("  САМАНТА  ") && !wake.canRotate)
        precondition(wake.partial("Саманта,") && !wake.accepts("Саманта,"))
        precondition(wake.partial("Саманта открой") && !wake.partial("Сверни Safari"))
        precondition(wake.partial("Саманта") && !wake.partial(""))
        for text in ["", "Саманта", "Саманта.", "Саманта, ...", "Samantha, открой",
                     "привет Саманта", "Самантаже, открой",
                     "Саманта " + String(repeating: "а", count: 249)] {
            precondition(!wake.accepts(text))
        }
        precondition(wake.accepts("Саманта " + String(repeating: "а", count: 248)))
        precondition(wake.accepts("САМАНТА, сверни окно"))
        precondition(wake.accepts("Саманта. открой"))
        precondition(wake.accepts("Саманта: открой"))
        precondition(!wake.advance(.silence, mode: 3, available: true))
        precondition(wake.mayReplay)
        for reason in [WakeSession.Outcome.ignored, .silence, .confirmed] {
            precondition(wake.begin(mode: 1))
            for n in 1...20 {
                wake.listening()
                precondition(wake.advance(reason, mode: 1, available: true) == (n < 20))
            }
            precondition(!wake.enabled)
        }
        for mode in 1...4 {
            precondition(wake.begin(mode: mode))
            precondition(!wake.advance(.stop, mode: mode, available: true))
            precondition(!wake.advance(.confirmed, mode: mode, available: true))
            precondition(!wake.partial("Саманта"))
            precondition(wake.begin(mode: mode))
            precondition(!wake.advance(.confirmed, mode: mode, available: false))
            precondition(wake.begin(mode: mode))
            precondition(!wake.advance(.ignored, mode: 0, available: true))
        }
    }
}
