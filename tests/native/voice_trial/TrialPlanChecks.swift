// Copyright 2026 Computer Use Agent contributors
import Foundation

@main
struct TrialPlanChecks {
    static func main() {
        for plan in [TrialPlan.safari, .calculator, .clarify, .unsupported] {
            precondition(TrialPlan.parse(Data(" \n\(plan.rawValue)\t".utf8)) == plan)
        }
        let padded = Data(("safari" + String(repeating: " ", count: 122)).utf8)
        precondition(TrialPlan.parse(padded) == .safari)
        precondition(TrialPlan.parse(padded + Data([32])) == nil)
        for malformed in ["", " ", "Safari", "safari\ncalculator", "safari\nsafari",
                          "safari.", "safari\u{0}", "\"calculator\"", "open_app"] {
            precondition(TrialPlan.parse(Data(malformed.utf8)) == nil)
        }
        precondition(TrialPlan.parse(Data("safari".utf8) + Data([0xff])) == nil)
        precondition(TrialPlan.request("  САМАНТА, открой Safari.  ") == "открой Safari.")
        precondition(TrialPlan.request("Саманта,открой Сафари") == "открой Сафари")
        precondition(TrialPlan.request("саманта\tЗапусти Калькулятор") == "Запусти Калькулятор")
        for invalid in ["", "открой Safari", "Привет Саманта открой Safari",
                        "Самантаже открой Safari", "Саманта", "Саманта, \n",
                        "Саманта\u{00a0}\u{0001}", "Саманта, ..."] {
            precondition(TrialPlan.request(invalid) == nil)
        }
        let limit = "Саманта " + String(repeating: "и\u{0306}", count: 124)
        precondition(limit.unicodeScalars.count == 256)
        precondition(TrialPlan.request(limit) != nil)
        precondition(TrialPlan.request(limit + " ") == nil)
        precondition(TrialPlan.request(String(repeating: " ", count: 4097)) == nil)
    }
}
