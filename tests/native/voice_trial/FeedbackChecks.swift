// Copyright 2026 Computer Use Agent contributors
@main
struct FeedbackChecks {
    static func main() {
        var feedback = TrialFeedback()
        let old = feedback.show("А\nБ\u{0001}В", now: 0)
        precondition(feedback.message == "Распознано «А Б В»")
        precondition(!feedback.expire(old, now: 14.999))
        let new = feedback.show("  \t ", now: 10)
        precondition(feedback.message.contains("пустой"))
        precondition(!feedback.expire(old, now: 15))
        precondition(feedback.expire(new, now: 25))
        precondition(feedback.message.isEmpty)
        for size in 79...81 {
            let input = String(repeating: "я", count: size)
            _ = feedback.show(input, now: 30)
            precondition(feedback.message.filter { $0 == "я" }.count == min(80, size))
            precondition(feedback.message.contains("…") == (size > 80))
            feedback.clear()
            precondition(feedback.message.isEmpty)
        }
    }
}
