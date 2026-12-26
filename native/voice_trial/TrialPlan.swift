// Copyright 2026 Computer Use Agent contributors
import Foundation

/// Only these outcomes may cross the local planner boundary.
enum TrialPlan: String {
    case safari, calculator, clarify, unsupported

    static func parse(_ data: Data) -> TrialPlan? {
        guard data.count <= 128, let text = String(data: data, encoding: .utf8) else {
            return nil
        }
        return TrialPlan(rawValue: text.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    /// Keep the original wording of the request, excluding the wake word.
    static func request(_ text: String) -> String? {
        guard text.utf8.count <= 4096, text.unicodeScalars.count <= 256 else { return nil }
        let phrase = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let wake = "саманта"
        guard phrase.prefix(wake.count).lowercased() == wake else { return nil }
        let suffix = phrase.dropFirst(wake.count)
        guard let separator = suffix.first, separator.isWhitespace || separator == "," else {
            return nil
        }
        let command = suffix.dropFirst().trimmingCharacters(in: .whitespacesAndNewlines)
        guard command.rangeOfCharacter(from: .alphanumerics) != nil else { return nil }
        return command
    }
}
