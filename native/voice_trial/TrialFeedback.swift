// Copyright 2026 Computer Use Agent contributors
import Foundation

struct TrialFeedback {
    static let lifetime: TimeInterval = 15
    private var token: UUID?
    private var expiry: TimeInterval = 0
    private(set) var message = ""

    mutating func show(_ text: String, now: TimeInterval) -> UUID {
        let id = UUID()
        token = id
        expiry = now + Self.lifetime
        let separators = CharacterSet.controlCharacters.union(.whitespacesAndNewlines)
        let line = text.components(separatedBy: separators).filter { !$0.isEmpty }.joined(separator: " ")
        let preview = String(line.prefix(80)) + (line.count > 80 ? "…" : "")
        message = line.isEmpty ? "Распознаватель вернул пустой текст." : "Распознано «\(preview)»"
        return id
    }

    mutating func expire(_ id: UUID, now: TimeInterval) -> Bool {
        guard token == id, now >= expiry else { return false }
        clear()
        return true
    }

    mutating func clear() {
        token = nil
        message = ""
    }
}
