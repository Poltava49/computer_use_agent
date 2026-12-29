import Foundation
import CoreFoundation

enum SystemUIValidation {
    static func identifier(_ value: String) -> Bool {
        guard value == value.lowercased(), value.utf8.count == 36,
              let uuid = UUID(uuidString: value) else { return false }
        let bytes = uuid.uuid
        return bytes.6 & 0xf0 == 0x40 && bytes.8 & 0xc0 == 0x80
    }
    static func text(_ value: String, limit: Int = 4096, bytes: Int = 16384) -> Bool {
        value.unicodeScalars.count <= limit && value.utf8.count <= bytes &&
        !value.unicodeScalars.contains(where: CharacterSet.controlCharacters.contains)
    }
    static func fields(_ raw: Any?, _ names: Set<String>) -> [String: Any]? {
        guard let value = raw as? [String: Any], Set(value.keys) == names else { return nil }
        return value
    }
    static func boolean(_ value: Any?) -> Bool? {
        guard let number = value as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID()
        else { return nil }
        return number.boolValue
    }
    static func integer(_ value: Any?) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              !["f", "d"].contains(String(cString: number.objCType)),
              number.doubleValue.isFinite, number.doubleValue.rounded() == number.doubleValue,
              number.doubleValue >= 0, number.doubleValue <= 9007199254740991 else { return nil }
        return number.intValue
    }
}

enum SystemUIDirection: String, Sendable, CaseIterable { case up, down, left, right }
enum SystemUIKey: String, Sendable { case tab, shiftTab = "shift_tab", escape }

struct SystemUIState: Equatable, Sendable {
    enum Payload: Equatable, Sendable {
        case button(expanded: Bool?)
        case checkbox(checked: Bool)
        case text(writable: Bool, protected: Bool, value: String?)
        case scroll(vertical: Bool, horizontal: Bool)
        case pressable
        case other
    }
    let enabled: Bool
    let visible: Bool?
    let focused: Bool?
    let payload: Payload
    let support: Set<UICapability>
    let actionsKnown: Bool

    init?(enabled: Bool, visible: Bool? = nil, focused: Bool? = nil,
          payload: Payload, support: Set<UICapability> = [], actionsKnown: Bool = true) {
        guard actionsKnown || (payload == .other && support.isEmpty) else { return nil }
        let possible: Set<UICapability>
        switch payload {
        case .button, .checkbox: possible = [.press]
        case .pressable:
            guard support.isSubset(of: [.press]) else { return nil }
            possible = [.press]
        case .text(let writable, let protected, let value):
            guard !(protected && value != nil),
                  value.map({ SystemUIValidation.text($0) }) ?? true else { return nil }
            possible = writable && !protected && value != nil ? [.replaceText] : []
        case .scroll(let vertical, let horizontal):
            possible = vertical || horizontal ? [.scroll] : []
        case .other: possible = []
        }
        guard support.isSubset(of: possible.union([.key])) else { return nil }
        self.enabled = enabled; self.visible = visible; self.focused = focused
        self.payload = payload; self.support = support
        self.actionsKnown = actionsKnown
    }
    var capabilities: Set<UICapability> { enabled && actionsKnown ? support : [] }
    var kind: String {
        switch payload {
        case .button: return "button"; case .checkbox: return "checkbox"
        case .text: return "text"; case .scroll: return "scroll"; case .other: return "other"
        case .pressable: return "pressable"
        }
    }
    var object: [String: Any] {
        let payload: [String: Any]
        switch self.payload {
        case .button(let expanded): payload = ["expanded": expanded as Any? ?? NSNull()]
        case .checkbox(let checked): payload = ["checked": checked]
        case .text(let writable, let protected, let value):
            payload = ["writable": writable, "protected": protected, "value": value as Any? ?? NSNull()]
        case .scroll(let vertical, let horizontal): payload = ["vertical": vertical, "horizontal": horizontal]
        case .other, .pressable: payload = [:]
        }
        var object: [String: Any] = ["kind": kind, "enabled": enabled,
            "visible": visible as Any? ?? NSNull(),
            "focused": focused as Any? ?? NSNull(), "payload": payload]
        if !actionsKnown { object["actions_known"] = false }
        return object
    }
}

enum SystemUIAction: Equatable, Sendable {
    case press(targetRef: String)
    case replaceText(targetRef: String, text: String)
    case scroll(targetRef: String, direction: SystemUIDirection)
    case key(targetRef: String, key: SystemUIKey)
    var targetRef: String {
        switch self {
        case .press(let ref), .replaceText(let ref, _), .scroll(let ref, _), .key(let ref, _): return ref
        }
    }
    var capability: UICapability {
        switch self { case .press: return .press; case .replaceText: return .replaceText
        case .scroll: return .scroll; case .key: return .key }
    }
    var valid: Bool {
        guard SystemUIValidation.identifier(targetRef) else { return false }
        if case .replaceText(_, let text) = self { return SystemUIValidation.text(text) }
        return true
    }
    var object: [String: Any] {
        switch self {
        case .press(let ref): return ["kind": "press", "target_ref": ref]
        case .replaceText(let ref, let text): return ["kind": "replace_text", "target_ref": ref, "text": text]
        case .scroll(let ref, let direction): return ["kind": "scroll", "target_ref": ref, "direction": direction.rawValue, "steps": 1]
        case .key(let ref, let key): return ["kind": "key", "target_ref": ref, "key": key.rawValue, "modifiers": [String]()]
        }
    }
    static func parse(_ raw: Any?) -> Self? {
        guard let value = raw as? [String: Any], let kind = value["kind"] as? String,
              let ref = value["target_ref"] as? String, SystemUIValidation.identifier(ref) else { return nil }
        switch kind {
        case "press":
            guard SystemUIValidation.fields(value, ["kind", "target_ref"]) != nil else { return nil }
            return .press(targetRef: ref)
        case "replace_text":
            guard SystemUIValidation.fields(value, ["kind", "target_ref", "text"]) != nil,
                  let text = value["text"] as? String, SystemUIValidation.text(text) else { return nil }
            return .replaceText(targetRef: ref, text: text)
        case "scroll":
            guard SystemUIValidation.fields(value, ["kind", "target_ref", "direction", "steps"]) != nil,
                  let raw = value["direction"] as? String, let direction = SystemUIDirection(rawValue: raw),
                  SystemUIValidation.integer(value["steps"]) == 1 else { return nil }
            return .scroll(targetRef: ref, direction: direction)
        case "key":
            guard SystemUIValidation.fields(value, ["kind", "target_ref", "key", "modifiers"]) != nil,
                  let raw = value["key"] as? String, let key = SystemUIKey(rawValue: raw),
                  let modifiers = value["modifiers"] as? [Any], modifiers.isEmpty else { return nil }
            return .key(targetRef: ref, key: key)
        default: return nil
        }
    }
}

enum SystemUIPostcondition: Equatable, Sendable {
    case expanded(targetRef: String, desired: Bool)
    case checked(targetRef: String, desired: Bool)
    case textEquals(targetRef: String, desiredText: String)
    case focusIs(targetRef: String), visible(targetRef: String), absent(targetRef: String)
    var targetRef: String {
        switch self {
        case .expanded(let ref, _), .checked(let ref, _), .textEquals(let ref, _),
             .focusIs(let ref), .visible(let ref), .absent(let ref): return ref
        }
    }
    var valid: Bool {
        guard SystemUIValidation.identifier(targetRef) else { return false }
        if case .textEquals(_, let text) = self { return SystemUIValidation.text(text) }
        return true
    }
    var object: [String: Any] {
        switch self {
        case .expanded(let ref, let desired): return ["kind": "expanded", "target_ref": ref, "desired": desired]
        case .checked(let ref, let desired): return ["kind": "checked", "target_ref": ref, "desired": desired]
        case .textEquals(let ref, let text): return ["kind": "text_equals", "target_ref": ref, "desired_text": text]
        case .focusIs(let ref): return ["kind": "focus_is", "target_ref": ref]
        case .visible(let ref): return ["kind": "visible", "target_ref": ref]
        case .absent(let ref): return ["kind": "absent", "target_ref": ref]
        }
    }
    static func parse(_ raw: Any?) -> Self? {
        guard let value = raw as? [String: Any], let kind = value["kind"] as? String,
              let ref = value["target_ref"] as? String, SystemUIValidation.identifier(ref) else { return nil }
        switch kind {
        case "expanded", "checked":
            guard SystemUIValidation.fields(value, ["kind", "target_ref", "desired"]) != nil,
                  let desired = SystemUIValidation.boolean(value["desired"]) else { return nil }
            return kind == "expanded" ? .expanded(targetRef: ref, desired: desired) : .checked(targetRef: ref, desired: desired)
        case "text_equals":
            guard SystemUIValidation.fields(value, ["kind", "target_ref", "desired_text"]) != nil,
                  let text = value["desired_text"] as? String, SystemUIValidation.text(text) else { return nil }
            return .textEquals(targetRef: ref, desiredText: text)
        case "focus_is", "visible", "absent":
            guard SystemUIValidation.fields(value, ["kind", "target_ref"]) != nil else { return nil }
            switch kind { case "focus_is": return .focusIs(targetRef: ref)
            case "visible": return .visible(targetRef: ref); default: return .absent(targetRef: ref) }
        default: return nil
        }
    }
    func matches(_ element: UIElement?) -> Bool? {
        if case .absent = self { return element == nil }
        guard let element, case .system(let state) = element.state else { return nil }
        switch (self, state.payload) {
        case (.expanded(_, let desired), .button(let expanded)): return expanded.map { $0 == desired }
        case (.checked(_, let desired), .checkbox(let checked)): return checked == desired
        case (.textEquals(_, let desired), .text(_, let protected, let value)):
            return !protected ? value.map { $0 == desired } : nil
        case (.focusIs, _): return state.focused
        case (.visible, _): return state.visible
        default: return nil
        }
    }
}

struct SystemUIObservation: Equatable, Sendable {
    let ui: UIObservation
    let contextRef: String
    let generation: Int
    let capturedAt: TimeInterval
    let expiresAt: TimeInterval
    init?(ui: UIObservation, contextRef: String, generation: Int,
          capturedAt: TimeInterval, expiresAt: TimeInterval) {
        guard SystemUIValidation.identifier(ui.snapshotID), SystemUIValidation.identifier(contextRef),
              generation >= 0, generation <= 9007199254740991,
              capturedAt.isFinite, expiresAt.isFinite, capturedAt <= expiresAt,
              expiresAt <= capturedAt + 2,
              ui.elements.allSatisfy({ if case .system = $0.state { return true }; return false })
        else { return nil }
        self.ui = ui; self.contextRef = contextRef; self.generation = generation
        self.capturedAt = capturedAt; self.expiresAt = expiresAt
    }
    var snapshotID: String { ui.snapshotID }
    var elements: [UIElement] { ui.elements }
    var object: [String: Any] {
        ["schema_version": 1, "snapshot_id": snapshotID, "context_ref": contextRef,
         "generation": generation, "captured_at": capturedAt, "expires_at": expiresAt,
         "elements": elements.compactMap { item -> [String: Any]? in
            guard case .system(let state) = item.state else { return nil }
            return ["ref": item.ref, "role": item.role.systemName, "name": item.name,
                    "state": state.object, "capabilities": item.capabilities.map(\.systemName).sorted()]
         }]
    }
}

struct SystemUIPlan: Equatable, Sendable {
    let snapshotID: String
    let contextRef: String
    let action: SystemUIAction
    let postcondition: SystemUIPostcondition
    init?(snapshotID: String, contextRef: String, action: SystemUIAction,
          postcondition: SystemUIPostcondition) {
        guard SystemUIValidation.identifier(snapshotID), SystemUIValidation.identifier(contextRef),
              action.valid, postcondition.valid else { return nil }
        switch (action, postcondition) {
        case (.replaceText(let ref, let text), .textEquals(let target, let desired)):
            guard ref == target, text == desired else { return nil }
        case (.press, .expanded), (.press, .checked), (.press, .visible), (.press, .absent),
             (.scroll, .visible), (.key, .focusIs), (.key, .visible), (.key, .absent): break
        default: return nil
        }
        self.snapshotID = snapshotID; self.contextRef = contextRef
        self.action = action; self.postcondition = postcondition
    }
    func valid(in observation: SystemUIObservation) -> Bool {
        guard snapshotID == observation.snapshotID, contextRef == observation.contextRef,
              let target = observation.elements.first(where: { $0.ref == action.targetRef }),
              case .system(let state) = target.state,
              target.capabilities.contains(action.capability),
              let goal = observation.elements.first(where: { $0.ref == postcondition.targetRef }),
              postcondition.matches(goal) == false else { return false }
        if case .pressable = state.payload {
            switch postcondition {
            case .visible, .absent: break
            default: return false
            }
        }
        if case .scroll(_, let direction) = action {
            guard case .scroll(let vertical, let horizontal) = state.payload else { return false }
            return (direction == .up || direction == .down) ? vertical : horizontal
        }
        return true
    }
}

extension UIRole {
    var systemName: String {
        switch self { case .button: return "button"; case .checkbox: return "checkbox"
        case .textField: return "text_field"; case .textArea: return "text_area"
        case .scrollArea: return "scroll_area"; case .other: return "other"; case .text: return "text" }
    }
}
extension UICapability {
    var systemName: String {
        switch self { case .press: return "press"; case .replaceText: return "replace_text"
        case .scroll: return "scroll"; case .key: return "key"
        case .expand: return "expand"; case .setChecked: return "set_checked" }
    }
}

/// The Foundation decoder loses duplicate keys and sometimes numeric token kinds.
enum SystemUIJSON {
    private struct Floating { let value: Double }
    private struct Reader {
        let bytes: [UInt8]
        var index = 0
        mutating func space() { while index < bytes.count && [9, 10, 13, 32].contains(bytes[index]) { index += 1 } }
        mutating func string() -> String? {
            guard index < bytes.count, bytes[index] == 34 else { return nil }
            let start = index
            index += 1
            var escaped = false
            while index < bytes.count {
                let byte = bytes[index]; index += 1
                if byte == 34 && !escaped {
                    let token = Data(bytes[start..<index])
                    return (try? JSONSerialization.jsonObject(with: token, options: [.fragmentsAllowed])) as? String
                }
                if byte < 32 { return nil }
                escaped = byte == 92 && !escaped
            }
            return nil
        }
        mutating func value(_ depth: Int) -> Any? {
            space()
            guard depth <= 64, index < bytes.count else { return nil }
            let first = bytes[index]
            if first == 34 { return string() }
            if first == 123 {
                index += 1; space()
                var object = [String: Any]()
                if index < bytes.count && bytes[index] == 125 { index += 1; return object }
                while index < bytes.count {
                    space()
                    guard let key = string(), object[key] == nil else { return nil }
                    space()
                    guard index < bytes.count && bytes[index] == 58 else { return nil }
                    index += 1
                    guard let child = value(depth + 1) else { return nil }
                    object[key] = child; space()
                    guard index < bytes.count else { return nil }
                    let separator = bytes[index]; index += 1
                    if separator == 125 { return object }
                    guard separator == 44 else { return nil }
                }
                return nil
            }
            if first == 91 {
                index += 1; space()
                var array = [Any]()
                if index < bytes.count && bytes[index] == 93 { index += 1; return array }
                while index < bytes.count {
                    guard let child = value(depth + 1) else { return nil }
                    array.append(child); space()
                    guard index < bytes.count else { return nil }
                    let separator = bytes[index]; index += 1
                    if separator == 93 { return array }
                    guard separator == 44 else { return nil }
                }
                return nil
            }
            let start = index
            while index < bytes.count && ![9, 10, 13, 32, 44, 93, 125].contains(bytes[index]) { index += 1 }
            guard index > start else { return nil }
            let token = String(decoding: bytes[start..<index], as: UTF8.self)
            if token == "true" { return true }
            if token == "false" { return false }
            if token == "null" { return NSNull() }
            guard let number = try? JSONSerialization.jsonObject(with: Data(token.utf8), options: [.fragmentsAllowed]),
                  number is NSNumber else { return nil }
            if !token.contains("."), !token.contains("e"), !token.contains("E"), let integer = Int64(token) {
                return NSNumber(value: integer)
            }
            guard let floating = Double(token), floating.isFinite else { return nil }
            return Floating(value: floating)
        }
    }
    static func parse(_ data: Data, maxBytes: Int = 262144) -> Any? {
        guard data.count <= maxBytes else { return nil }
        var reader = Reader(bytes: Array(data))
        guard let value = reader.value(0) else { return nil }
        reader.space()
        return reader.index == reader.bytes.count ? value : nil
    }
    static func object(_ data: Data, maxBytes: Int = 262144) -> [String: Any]? {
        parse(data, maxBytes: maxBytes) as? [String: Any]
    }
}

enum SystemUIStatus: String, Sendable { case verified, rejected, cancelled, limitReached = "limit_reached", unknown }
enum SystemUIEffect: String, Sendable { case notSent = "not_sent", attempted }
struct SystemUIExecution: Sendable {
    let status: SystemUIStatus
    let effect: SystemUIEffect
    let reason: String
    let observation: SystemUIObservation?
}
