// Copyright 2026 Computer Use Agent contributors
import Foundation

private func check(_ condition: @autoclosure () -> Bool, _ id: String) {
    if !condition() { print("FAIL " + id); exit(1) }
}
@main struct OpaqueSplitterStateChecks {
    static func canonical(_ value: [String: Any]) -> Data {
        try! JSONSerialization.data(withJSONObject: value, options: [.sortedKeys])
    }
    static func main() {
        let payloads: [SystemUIState.Payload] = [.button(expanded: false), .checkbox(checked: false),
            .text(writable: true, protected: false, value: "synthetic"),
            .scroll(vertical: true, horizontal: false), .pressable, .other]
        var cases = 0
        for enabled in [false, true] {
            for payload in payloads {
                for support: Set<UICapability> in [[], [.press], [.replaceText], [.scroll], [.key]] {
                    let value = SystemUIState(enabled: enabled, payload: payload,
                        support: support, actionsKnown: false)
                    check((value != nil) == (payload == .other && support.isEmpty), "unknown_init_constraints")
                    if let value { check(value.capabilities.isEmpty, "unknown_no_rights") }
                    cases += 1
                }
            }
        }
        for payload in payloads {
            let known = SystemUIState(enabled: true, visible: nil, focused: false, payload: payload)!
            let explicit = SystemUIState(enabled: true, visible: nil, focused: false, payload: payload, actionsKnown: true)!
            check(known == explicit && known.actionsKnown, "default_known_preserved")
            check(known.object["actions_known"] == nil, "known_object_no_new_key")
            let expected: [String: Any] = ["kind": known.kind, "enabled": true, "visible": NSNull(),
                "focused": false, "payload": {
                    switch payload {
                    case .button(let value): return ["expanded": value as Any? ?? NSNull()]
                    case .checkbox(let value): return ["checked": value]
                    case .text(let writable, let protected, let value):
                        return ["writable": writable, "protected": protected, "value": value as Any? ?? NSNull()]
                    case .scroll(let vertical, let horizontal): return ["vertical": vertical, "horizontal": horizontal]
                    case .pressable, .other: return [:]
                    }
                }() as [String: Any]]
            check(canonical(known.object) == canonical(expected), "known_serialization_unchanged")
            cases += 1
        }
        let unknown = SystemUIState(enabled: true, visible: true, focused: false, payload: .other, actionsKnown: false)!
        let known = SystemUIState(enabled: true, visible: true, focused: false, payload: .other)!
        check(unknown != known && unknown.object["actions_known"] as? Bool == false, "unknown_distinct_and_marked")
        let expected = known.object.merging(["actions_known": false]) { _, new in new }
        check(canonical(unknown.object) == canonical(expected), "unknown_only_explicit_marker")
        print("PASS opaque splitter state cases=\(cases + 2)")
    }
}
