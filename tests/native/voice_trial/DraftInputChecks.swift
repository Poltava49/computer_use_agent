import Foundation

@main
struct DraftInputChecks {
    static func main() {
        for request in ["перенеси встречу на пятницу", "пусть встреча будет в пятницу",
                        "вместо среды — пятница", "оставь e\u{301}"] {
            let actual = TrialPlan.request("Саманта, " + request)
            precondition(actual?.utf8.elementsEqual(request.utf8) == true)
        }
        let boundary = "Саманта " + String(repeating: "и\u{306}", count: 124)
        precondition(boundary.unicodeScalars.count == 256)
        precondition(TrialPlan.request(boundary) != nil)
        for invalid in [boundary + " ", "Саманта", "Самантаже, измени", "измени",
                        "Саманта, ...", "Саманта " + String(repeating: "a", count: 4082)] {
            precondition(TrialPlan.request(invalid) == nil)
        }
    }
}
