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
        try? entry(text).get()
    }

    enum Rejection: Error { case wrongWake, missingRequest }

    static func isWakeSeparator(_ character: Character) -> Bool {
        character.isWhitespace || character == "," || character == "." || character == ":"
    }

    static func entry(_ text: String) -> Result<String, Rejection> {
        guard text.utf8.count <= 4096, text.unicodeScalars.count <= 256 else {
            return .failure(.wrongWake)
        }
        let phrase = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let wake = "саманта"
        guard phrase.prefix(wake.count).lowercased() == wake else { return .failure(.wrongWake) }
        let suffix = phrase.dropFirst(wake.count)
        if suffix.isEmpty || suffix == "." { return .failure(.missingRequest) }
        guard let separator = suffix.first, isWakeSeparator(separator) else {
            return .failure(.wrongWake)
        }
        let command = suffix.dropFirst().trimmingCharacters(in: .whitespacesAndNewlines)
        guard command.rangeOfCharacter(from: .alphanumerics) != nil else {
            return .failure(.missingRequest)
        }
        return .success(command)
    }
}
