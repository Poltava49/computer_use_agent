// Copyright 2026 Computer Use Agent contributors
import Foundation

@main struct WakeGateConsistencyChecks {
    static func main() {
        var wake = WakeSession()
        precondition(wake.begin(mode: 3))
        for separator in [" ", "\t", ",", ".", ":"] {
            precondition(wake.partial("Саманта" + separator))
            precondition(!wake.accepts("Саманта" + separator))
            precondition(wake.accepts("Саманта" + separator + "проверь состояние"))
            precondition(!wake.accepts("проверь состояние"))
        }
        for text in ["Саманда. проверь", "Samantha: проверь", "Самантаже. проверь",
                     "Саман", "Саманта! проверь", "Ой, Саманта: проверь", ""] {
            precondition(!wake.partial(text) && !wake.accepts(text))
        }
        for text in ["Саманта", "Саманта,", "Саманта.", "Саманта:"] {
            var pause = TrialPause()
            let token = pause.armPartial(now: 0, partial: text)!
            precondition(pause.delay == 5 && !pause.consume(token, now: 4.999))
            precondition(pause.consume(token, now: 5))
            precondition(!pause.consume(token, now: 6))
        }
        var pause = TrialPause()
        let old = pause.armPartial(now: 0, partial: "Саманта:")!
        let current = pause.armPartial(now: 1, partial: "Саманта: проверь")!
        precondition(pause.delay == 1.5 && !pause.consume(old, now: 10))
        precondition(pause.armPartial(now: 2, partial: "") == nil)
        precondition(!pause.consume(current, now: 2.499))
        precondition(pause.consume(current, now: 2.5))
        print("Wake gate consistency checks OK")
    }
}
