// Copyright 2026 Computer Use Agent contributors
import AppKit
import ApplicationServices
import CryptoKit
import Foundation

private func check(_ condition: @autoclosure () -> Bool, _ id: String) {
    if !condition() { print("FAIL " + id); exit(1) }
}
final class NSRunningApplication: NSObject {
    static func runningApplications(withBundleIdentifier: String) -> [NSRunningApplication] { [] }
    var processIdentifier: pid_t = 123
    var launchDate: Date? = Date(timeIntervalSince1970: 1)
    var isTerminated = false
    var isHidden = false
    var localizedName: String? = "CANARY_APP"
}
final class NSWorkspace {
    static let shared = NSWorkspace()
    var frontmostApplication: NSRunningApplication? = NSRunningApplication()
}
enum NativeShadow {
    enum Shape { case single, pair, chain(Int), wide(Int), duplicate, web, checkbox, scroll }
    static var shape = Shape.single
    static var handles: [String: CFString] = [:]
    static var injection = "none"
    static var visible: Bool? = true
    static var changedRole = false
    static var calls: [String] = []
    static var clockReads = 0
    static var time: TimeInterval = 1
    static func now() -> TimeInterval { clockReads += 1; return time }
    static func record(_ name: String) { calls.append(name) }
    static func key(_ element: AXUIElement) -> String { unsafeBitCast(element, to: CFString.self) as String }
    static func handle(_ key: String) -> AXUIElement {
        if handles[key] == nil { handles[key] = key as CFString }
        return unsafeBitCast(handles[key]!, to: AXUIElement.self)
    }
    static func children(_ element: AXUIElement, _ attribute: String = kAXChildrenAttribute) -> [AXUIElement] {
        let key = key(element)
        if attribute == "AXVisibleChildren" { return key == "node1" ? [handle("foreign")] : [] }
        let keys: [String]
        switch shape {
        case .single: keys = []
        case .pair, .web, .checkbox: keys = key == "window" ? ["node1"] : []
        case .scroll:
            keys = key == "window" ? ["node1"] : key == "node1" ? ["node2"] : []
        case .duplicate: keys = key == "window" ? ["node1", "node1"] : []
        case .wide(let count): keys = key == "window" ? (1...count).map { "node\($0)" } : []
        case .chain(let count):
            if key == "window" { keys = count > 0 ? ["node1"] : [] }
            else if let index = Int(key.dropFirst(4)), index < count { keys = ["node\(index + 1)"] }
            else { keys = [] }
        }
        return keys.map(handle)
    }
    static func role(_ element: AXUIElement) -> String {
        let key = key(element)
        if key == "window" { return changedRole ? kAXGroupRole : kAXWindowRole }
        switch shape {
        case .web where key == "node1": return "AXWebArea"
        case .checkbox where key == "node1": return kAXCheckBoxRole
        case .scroll where key == "node1": return kAXScrollAreaRole
        default: return kAXGroupRole
        }
    }
    static func attribute(_ name: CFString) -> String {
        switch name as String {
        case kAXFocusedWindowAttribute: return "focused_window"
        case kAXRoleAttribute: return "role"
        case kAXTitleAttribute: return "title"
        case kAXDescriptionAttribute: return "description"
        case kAXEnabledAttribute: return "enabled"
        case "AXVisible": return "visible"
        case kAXFocusedAttribute: return "focused"
        case kAXURLAttribute: return "url"
        case kAXDocumentAttribute: return "document"
        case kAXValueAttribute: return "value"
        default: return "other"
        }
    }
    static func clearTrace() { calls = []; clockReads = 0 }
    static func golden(_ name: String) {
        let raw = try! JSONSerialization.data(withJSONObject: calls)
        let hash = SHA256.hash(data: raw).map { String(format: "%02x", $0) }.joined()
        let data = try! JSONSerialization.data(withJSONObject: ["case": name, "ax_call_count": calls.count,
            "ax_trace_sha256": hash, "clock_reads": clockReads], options: [.sortedKeys])
        print(String(data: data, encoding: .utf8)!)
    }
}
func AXIsProcessTrusted() -> Bool { NativeShadow.record("trust"); return true }
func AXUIElementCreateApplication(_ pid: pid_t) -> AXUIElement {
    NativeShadow.record("create_application"); return NativeShadow.handle("application")
}
func AXUIElementGetTypeID() -> CFTypeID {
    NativeShadow.record("get_type_id"); return CFStringGetTypeID()
}
func AXUIElementSetMessagingTimeout(_ element: AXUIElement, _ timeout: Float) -> AXError {
    check(timeout > 0 && timeout <= 0.2, "timeout_cap")
    NativeShadow.record("timeout_\(timeout.bitPattern)"); return .success
}
func AXUIElementCopyAttributeValue(_ element: AXUIElement, _ name: CFString,
                                  _ output: UnsafeMutablePointer<CFTypeRef?>) -> AXError {
    NativeShadow.record("attribute_" + NativeShadow.attribute(name))
    switch name as String {
    case kAXFocusedWindowAttribute:
        if NativeShadow.injection == "window_error" { output.pointee = nil; return .failure }
        output.pointee = NativeShadow.handles["window"] ?? { _ = NativeShadow.handle("window"); return NativeShadow.handles["window"]! }()
    case kAXRoleAttribute:
        if NativeShadow.injection == "first_failure_expiry", NativeShadow.key(element) == "window" {
            NativeShadow.time = 4; output.pointee = nil; return .failure
        }
        if NativeShadow.injection == "missing_role" { output.pointee = nil; return .noValue }
        output.pointee = NativeShadow.role(element) as CFString
    case kAXTitleAttribute:
        output.pointee = (NativeShadow.injection == "invalid_name" ? "CANARY\nTITLE" : "CANARY_TITLE") as CFString
    case kAXDescriptionAttribute: output.pointee = "CANARY_DESCRIPTION" as CFString
    case kAXEnabledAttribute, kAXFocusedAttribute: output.pointee = kCFBooleanTrue
    case "AXVisible":
        if let visible = NativeShadow.visible { output.pointee = visible ? kCFBooleanTrue : kCFBooleanFalse }
        else { output.pointee = nil; return .noValue }
    case kAXValueAttribute:
        output.pointee = NSNumber(value: NativeShadow.injection == "checkbox_invalid" ? 2 : 0)
    case kAXURLAttribute: output.pointee = nil; return .noValue
    case kAXDocumentAttribute: output.pointee = "file:///CANARY_DOCUMENT" as CFString
    default: output.pointee = nil; return .attributeUnsupported
    }
    return .success
}
func AXUIElementCopyAttributeNames(_ element: AXUIElement,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("attribute_names")
    if NativeShadow.injection == "tree_names_error" { return .failure }
    var names = NativeShadow.children(element).isEmpty ? [] : [kAXChildrenAttribute]
    if case .scroll = NativeShadow.shape, NativeShadow.key(element) == "node1" { names.append("AXVisibleChildren") }
    output.pointee = names as CFArray; return .success
}
func AXUIElementGetAttributeValueCount(_ element: AXUIElement, _ name: CFString,
                                     _ count: UnsafeMutablePointer<CFIndex>) -> AXError {
    NativeShadow.record("children_count")
    switch NativeShadow.injection {
    case "tree_count_error": return .failure
    case "tree_count_negative": count.pointee = -1
    case "tree_count_overflow": count.pointee = 513
    default: count.pointee = NativeShadow.children(element, name as String).count
    }
    return .success
}
func AXUIElementCopyAttributeValues(_ element: AXUIElement, _ name: CFString,
                                  _ index: CFIndex, _ count: CFIndex,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("children_values")
    if NativeShadow.injection == "tree_values_error" { return .failure }
    if NativeShadow.injection == "child_type" { output.pointee = [NSNumber(value: 9)] as CFArray }
    else { output.pointee = NativeShadow.children(element, name as String) as CFArray }
    return .success
}
func AXUIElementCopyActionNames(_ element: AXUIElement,
                               _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("action_names")
    if NativeShadow.injection == "node_actions_error" { output.pointee = nil; return .failure }
    output.pointee = [] as CFArray; return .success
}
func AXUIElementIsAttributeSettable(_ element: AXUIElement, _ name: CFString,
                                  _ output: UnsafeMutablePointer<DarwinBoolean>) -> AXError {
    NativeShadow.record("settable"); output.pointee = DarwinBoolean(false); return .success
}
func AXUIElementGetPid(_ element: AXUIElement, _ output: UnsafeMutablePointer<pid_t>) -> AXError {
    preconditionFailure("unused legacy PID read blocked")
}
func AXUIElementSetAttributeValue(_ element: AXUIElement, _ name: CFString,
                                _ value: CFTypeRef) -> AXError { preconditionFailure("effects blocked") }
func AXUIElementPerformAction(_ element: AXUIElement, _ action: CFString) -> AXError { preconditionFailure("effects blocked") }
private func field(_ value: Any, _ name: String) -> Any? { Mirror(reflecting: value).children.first { $0.label == name }?.value }
private func enumeration(_ value: Any?) -> String? {
    guard let value else { return nil }
    if let raw = value as? any RawRepresentable { return raw.rawValue as? String }
    let mirror = Mirror(reflecting: value)
    return mirror.displayStyle == .optional ? mirror.children.first.flatMap { enumeration($0.value) } : nil
}
private func integer(_ value: Any?) -> Int? {
    guard let value else { return nil }
    if let integer = value as? Int { return integer }
    if let integer = value as? Int32 { return Int(integer) }
    let mirror = Mirror(reflecting: value)
    return mirror.displayStyle == .optional ? mirror.children.first.flatMap { integer($0.value) } : nil
}
enum TrialLog {
    enum Event { case wrongWake, missingRequest, generalOfferFailed, generalAuthorizeFailed }
    static var reads: [Any] = []
    static var advanceClockWhenLogging = false
    static func record(_ event: Event, attempt: Int = 0, code: Int? = nil) {}
    static func systemUIReadFailed(_ value: Any) {
        reads.append(value)
        if advanceClockWhenLogging { NativeShadow.time = 99 }
    }
    static func computerTaskFinished(_ value: Any) {}
}
@main struct ReadOrderingChecks {
    static func source(_ shape: NativeShadow.Shape = .single) -> SystemUIAXSource {
        NativeShadow.shape = shape
        let source = SystemUIAXSource(now: { NativeShadow.now() })
        guard case .success(let offer) = source.offerWindowResult(deadline: 3) else { print("FAIL setup_offer"); exit(2) }
        guard case .success = source.authorizeWindowResult(offer.token, taskDeadline: 60, deadline: 3) else { print("FAIL setup_authorize"); exit(2) }
        NativeShadow.clearTrace(); TrialLog.reads = []
        return source
    }
    static func diagnostic(_ operation: String, _ stage: String, _ reason: String? = nil, code: Int? = nil, index: Int = 0) {
        check(TrialLog.reads.count > index, "missing_diagnostic")
        let value = TrialLog.reads[index]
        check(enumeration(field(value, "operation")) == operation, "operation")
        check(enumeration(field(value, "stage")) == stage, "stage_" + stage)
        if let reason { check(enumeration(field(value, "reason")) == reason, "reason_" + reason) }
        if let code { check(integer(field(value, "axCode")) == code, "ax_code") }
        for (name, maximum) in [("nodes", 512), ("depth", 12), ("count", 512)] {
            if let count = integer(field(value, name)) { check((0...maximum).contains(count), "bounded_" + name) }
        }
    }
    static func main() {
        guard CommandLine.arguments.count == 2 else { print("FAIL case_required"); exit(2) }
        let name = CommandLine.arguments[1]
        let source: SystemUIAXSource
        let stage: String
        switch name {
        case "first_failure_expiry":
            source = self.source(.pair)
            NativeShadow.injection = name
            stage = "attribute"
        case "logging_clock":
            source = self.source()
            NativeShadow.injection = "node_actions_error"
            TrialLog.advanceClockWhenLogging = true
            stage = "node_actions"
        default: print("FAIL unknown_case"); exit(2)
        }
        let observation = source.observe(deadline: 3)
        check(observation == nil, "original_observe_nil")
        NativeShadow.golden(name)
        check(TrialLog.reads.count == 1, "single_failure_event")
        diagnostic("observe", stage, "ax_error", code: Int(AXError.failure.rawValue))
        if name == "first_failure_expiry" {
            check(NativeShadow.time == 4, "expiry_really_injected")
        } else {
            check(NativeShadow.time == 99, "logger_really_advanced_clock")
        }
        print("PASS " + name)
    }
}
