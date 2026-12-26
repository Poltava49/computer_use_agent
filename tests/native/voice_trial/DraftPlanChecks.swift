import Foundation

@main
struct DraftPlanChecks {
    static func main() throws {
        func parse(_ raw: String) -> DraftPlan? { DraftPlan.parse(Data(raw.utf8)) }
        precondition(parse(#"{"action":"clarify"}"#) == .clarify)
        precondition(parse(#"{"action":"unsupported"}"#) == .unsupported)
        let valid = #"{"text":"\uD83D\uDE00","action":"replace_text"}"#
        let padded = valid + String(repeating: " ", count: 4096 - valid.utf8.count)
        precondition(parse(padded) == .replaceText("😀"))
        precondition(parse(padded + "\t") == nil)
        precondition(DraftPlan.parse(Data(valid.utf8) + Data([255])) == nil)
        for raw in [
            "", "[]", "safari", valid + valid, valid + ".", String(valid.dropLast()),
            "\u{00a0}" + valid, #"{"action":"Clarify"}"#, #"{"action":null}"#,
            #"{"action":"clarify","text":""}"#, #"{"action":"replace_text"}"#,
            #"{"action":"replace_text","text":1}"#, #"{"action":"replace_text","text":null}"#,
            #"{"action":"replace_text","text":"\uD800"}"#,
            #"{"action":"replace_text","text":"\uDC00"}"#,
            #"{"action":"replace_text","text":"x","target":"Safari"}"#,
            #"{"action":"clarify","action":"clarify"}"#,
            #"{"action":"unsupported","\u0061ction":"clarify"}"#,
            #"{"action":"replace_text","text":"x","te\u0078t":"x"}"#,
            #"{"action":"replace_text","text":"x","text":"y"}"#,
        ] { precondition(parse(raw) == nil) }
        let limit = String(repeating: "😀", count: 256)
        for text in ["", " ", "\n\t\r\"\\\u{0}\u{202e}", "e\u{301}", limit, "open_app"] {
            let data = try JSONEncoder().encode(["action": "replace_text", "text": text])
            guard case .replaceText(let actual) = DraftPlan.parse(data) else { fatalError() }
            precondition(actual.utf8.elementsEqual(text.utf8))
        }
        for text in [limit + "a", String(repeating: "a", count: 257)] {
            let data = try JSONEncoder().encode(["action": "replace_text", "text": text])
            precondition(!DraftPlan.validText(text) && DraftPlan.parse(data) == nil)
        }
    }
}
