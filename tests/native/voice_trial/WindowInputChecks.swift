import Foundation

@main
struct WindowInputChecks {
    static func main() {
        for request in ["сверни Safari", "убери окно калькулятора в Dock"] {
            precondition(TrialPlan.request("Саманта, " + request) == request)
            precondition(TrialPlan.request(request) == nil)
        }
        precondition(TrialPlan.request("Самантаже, сверни Safari") == nil)
        precondition(TrialPlan.request("Саманта, ") == nil)
    }
}
