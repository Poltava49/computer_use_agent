import Foundation

@main
struct DraftPreviewChecks {
    static func main() throws {
        for text in ["", " ", "\n\t\r\"\\\u{0}\u{202e}", "e\u{301}", "\u{2066}a\u{2069}",
                     "\u{200e}\u{200f}\u{061c}", String(repeating: "😀", count: 256),
                     String(repeating: "\u{202e}", count: 256)] {
            let shown = DraftPlan.preview(text)
            let restored = try JSONDecoder().decode(String.self, from: Data(shown.utf8))
            precondition(restored.utf8.elementsEqual(text.utf8))
            precondition(!shown.unicodeScalars.contains {
                $0.value < 32 || $0.properties.isBidiControl
            })
        }
    }
}
