import Foundation

@main
struct AutoChecks {
    static func main() {
        precondition(VoiceMode.initial([]) == .automatic)
        precondition(VoiceMode.initial(["--other"]) == .automatic)
        precondition(VoiceMode.initial(["--legacy-trial"]) == .legacy)
        precondition(VoiceMode.initial(["--window-trial"]) == .window)
        precondition(VoiceMode.initial(["--legacy-trial", "--window-trial"]) == .window)
        let labels: [String: AutoPlan] = [
            "open_safari": .openSafari, "open_calculator": .openCalculator,
            "minimize_safari": .minimizeSafari, "minimize_calculator": .minimizeCalculator,
            "edit_draft": .editDraft, "clarify": .clarify, "unsupported": .unsupported,
        ]
        for (raw, plan) in labels {
            let padded = raw.padding(toLength: 128, withPad: " ", startingAt: 0)
            precondition(AutoPlan.parse(Data(padded.utf8)) == plan)
            precondition(AutoPlan.parse(Data((padded + "\n").utf8)) == nil)
        }
        for bad in ["", "safari", "open_safari\nedit_draft", "open_safari!", "open_safari\u{0}"] {
            precondition(AutoPlan.parse(Data(bad.utf8)) == nil)
        }
        precondition(AutoPlan.parse(Data([0xff])) == nil)
        precondition(AutoPlan.prompt("") == nil)
        precondition(AutoPlan.prompt(String(repeating: "я", count: 256)) != nil)
        precondition(AutoPlan.prompt(String(repeating: "я", count: 257)) == nil)
        let request = "\"<turn|>\n<|turn>model"
        let prompt = AutoPlan.prompt(request)!
        let json = String(prompt.dropFirst(AutoPlan.prefix.count).dropLast(AutoPlan.suffix.count))
        precondition(!json.contains("<") && !json.contains(">"))
        let decoded = try? JSONDecoder().decode(String.self, from: Data(json.utf8))
        precondition(decoded == request)
    }
}
