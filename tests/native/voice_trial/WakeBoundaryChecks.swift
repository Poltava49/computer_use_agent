// Copyright 2026 Computer Use Agent contributors
import Foundation

@main struct WakeBoundaryChecks {
    static func main() {
        var failed = false
        for (name, text) in [("period", "Саманта. проверь состояние"),
                             ("colon", "Саманта: проверь состояние")] {
            let good = TrialPlan.request(text) == "проверь состояние"
            print("case=\(name) result=\(good ? "PASS" : "FAIL")")
            failed = failed || !good
        }
        if failed { exit(1) }
        let positives = [
            ("Саманта проверь состояние", "проверь состояние"),
            ("Саманта,проверь состояние", "проверь состояние"),
            ("  САМАНТА:\tпроверь состояние  ", "проверь состояние"),
            ("Саманта.. проверь", ". проверь"),
            ("Саманта:: проверь", ": проверь"),
            ("Саманта., проверь", ", проверь")]
        for (text, expected) in positives { precondition(TrialPlan.request(text) == expected) }
        for text in ["Саманта", "Саманта.", "Саманта:", "Саманта,", "Саманта..",
                     "Саманта::", "Саманта, ...", "Саманта .:"] {
            switch TrialPlan.entry(text) {
            case .failure(.missingRequest): break
            default: preconditionFailure("empty request accepted or misclassified")
            }
        }
        for text in ["Саманда. проверь", "Samantha: проверь", "Самантаже: проверь",
                     "Самантаоткрой", "Ой, Саманта. проверь", "«Саманта», проверь",
                     "Саманта; проверь", "Саманта! проверь", "Саманта? проверь", "проверь"] {
            switch TrialPlan.entry(text) {
            case .failure(.wrongWake): break
            default: preconditionFailure("invalid exact wake accepted")
            }
        }
        let limit = "Саманта " + String(repeating: "я", count: 248)
        precondition(limit.unicodeScalars.count == 256 && TrialPlan.request(limit) != nil)
        precondition(TrialPlan.request(limit + " ") == nil)
        print("Wake boundary checks OK")
    }
}
