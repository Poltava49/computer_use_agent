import Foundation

@main
struct WindowPlanChecks {
    static func main() {
        for plan in [WindowPlan.safari, .calculator, .clarify, .unsupported] {
            let padded = Data((plan.rawValue + String(repeating: " ", count: 128 - plan.rawValue.utf8.count)).utf8)
            precondition(WindowPlan.parse(padded) == plan)
            precondition(WindowPlan.parse(padded + Data([32])) == nil)
            precondition(WindowPlan.parse(Data("\n\(plan.rawValue)\t".utf8)) == plan)
        }
        for bad in ["", "Safari", "minimize_Safari", "minimize_safari\nclarify",
                    "minimize_calculator.", "clarify\u{0}", "unsupported extra"] {
            precondition(WindowPlan.parse(Data(bad.utf8)) == nil)
        }
        precondition(WindowPlan.parse(Data([0xff])) == nil)
        precondition(WindowPlan.parse(Data("minimize_safari".utf8)) == .safari)
        precondition(WindowPlan.parse(Data("minimize_calculator".utf8)) == .calculator)
    }
}
