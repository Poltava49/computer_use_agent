// Copyright 2026 Computer Use Agent contributors
import Foundation

/// A proposal carries data only. The application owns the target and the grant.
enum DraftPlan: Equatable {
    case replaceText(String)
    case clarify
    case unsupported

    static func validText(_ text: String) -> Bool {
        text.utf8.count <= 1024 && text.unicodeScalars.count <= 256
    }

    static func parse(_ data: Data) -> DraftPlan? {
        guard data.count <= 4096, String(data: data, encoding: .utf8) != nil else { return nil }
        var input = DraftJSON(bytes: ArraySlice(data))
        guard input.accept(0x7B) else { return nil }
        var action: String?
        var text: String?
        repeat {
            guard let key = input.string(), input.accept(0x3A),
                  let value = input.string() else { return nil }
            // Check each decoded key before a dictionary could collapse duplicates.
            switch key {
            case "action" where action == nil: action = value
            case "text" where text == nil: text = value
            default: return nil
            }
        } while input.accept(0x2C)
        guard input.accept(0x7D), input.atEnd else { return nil }
        switch (action, text) {
        case ("replace_text", let value?) where validText(value): return .replaceText(value)
        case ("clarify", nil): return .clarify
        case ("unsupported", nil): return .unsupported
        default: return nil
        }
    }

    static func preview(_ text: String) -> String {
        var result = "\""
        for scalar in text.unicodeScalars {
            switch scalar {
            case "\"": result += "\\\""
            case "\\": result += "\\\\"
            case "\n": result += "\\n"
            case "\r": result += "\\r"
            case "\t": result += "\\t"
            default:
                switch scalar.properties.generalCategory {
                case .control, .format, .lineSeparator, .paragraphSeparator:
                    for unit in String(scalar).utf16 {
                        result += String(format: "\\u%04X", UInt32(unit))
                    }
                default: result.unicodeScalars.append(scalar)
                }
            }
        }
        return result + "\""
    }
}

/// A flat JSON object needs punctuation and string tokens only.
private struct DraftJSON {
    var bytes: ArraySlice<UInt8>

    mutating func skipSpace() {
        while let byte = bytes.first, [9, 10, 13, 32].contains(byte) {
            bytes.removeFirst()
        }
    }

    var atEnd: Bool {
        mutating get {
            skipSpace()
            return bytes.isEmpty
        }
    }

    mutating func accept(_ byte: UInt8) -> Bool {
        skipSpace()
        guard bytes.first == byte else { return false }
        bytes.removeFirst()
        return true
    }

    mutating func string() -> String? {
        skipSpace()
        let start = bytes
        guard bytes.popFirst() == 0x22 else { return nil }
        while let byte = bytes.popFirst() {
            if byte < 0x20 { return nil }
            if byte == 0x5C {
                guard bytes.popFirst() != nil else { return nil }
            } else if byte == 0x22 {
                let token = Data(start[..<bytes.startIndex])
                return try? JSONDecoder().decode(String.self, from: token)
            }
        }
        return nil
    }
}
