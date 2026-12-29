// Copyright 2026 Computer Use Agent contributors
import AppKit
import ApplicationServices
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
    static let app: CFString = "shadow-app" as CFString
    static let window: CFString = "shadow-window" as CFString
    static let splitter: CFString = "shadow-splitter" as CFString
    static let checkbox: CFString = "shadow-checkbox" as CFString
    static var failActions = false
    static var calls: [String] = []
    static var clockReads = 0
    static func now() -> TimeInterval { clockReads += 1; return 1 }
    static func record(_ name: String) { calls.append(name) }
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
        default: return "other"
        }
    }
}
func AXIsProcessTrusted() -> Bool { NativeShadow.record("trust"); return true }
func AXUIElementCreateApplication(_ pid: pid_t) -> AXUIElement {
    NativeShadow.record("create_application")
    return unsafeBitCast(NativeShadow.app, to: AXUIElement.self)
}
func AXUIElementGetTypeID() -> CFTypeID {
    NativeShadow.record("get_type_id"); return CFStringGetTypeID()
}
func AXUIElementSetMessagingTimeout(_ element: AXUIElement, _ timeout: Float) -> AXError {
    check(timeout > 0 && timeout <= 0.2, "timeout_cap")
    NativeShadow.record("timeout"); return .success
}
func AXUIElementCopyAttributeValue(_ element: AXUIElement, _ name: CFString,
                                  _ output: UnsafeMutablePointer<CFTypeRef?>) -> AXError {
    NativeShadow.record("attribute_" + NativeShadow.attribute(name))
    switch name as String {
    case kAXFocusedWindowAttribute: output.pointee = NativeShadow.window
    case kAXRoleAttribute:
        let role = CFEqual(element, NativeShadow.splitter) ? kAXSplitterRole : CFEqual(element, NativeShadow.checkbox) ? kAXCheckBoxRole : kAXWindowRole
        output.pointee = role as CFString
    case kAXValueAttribute: output.pointee = kCFBooleanFalse
    case kAXTitleAttribute: output.pointee = "CANARY_WINDOW_TITLE" as CFString
    case kAXDescriptionAttribute: output.pointee = "CANARY_DESCRIPTION" as CFString
    case kAXEnabledAttribute, "AXVisible", kAXFocusedAttribute: output.pointee = kCFBooleanTrue
    default: output.pointee = nil; return .attributeUnsupported
    }
    return .success
}
func AXUIElementCopyAttributeNames(_ element: AXUIElement,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("attribute_names"); output.pointee = (CFEqual(element, NativeShadow.window) ? [kAXChildrenAttribute] : []) as CFArray; return .success
}
func AXUIElementGetAttributeValueCount(_ element: AXUIElement, _ name: CFString,
                                     _ count: UnsafeMutablePointer<CFIndex>) -> AXError {
    NativeShadow.record("children_count"); count.pointee = CFEqual(element, NativeShadow.window) ? 2 : 0; return .success
}
func AXUIElementCopyAttributeValues(_ element: AXUIElement, _ name: CFString,
                                  _ index: CFIndex, _ count: CFIndex,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("children_values"); output.pointee = (CFEqual(element, NativeShadow.window) ? [NativeShadow.splitter, NativeShadow.checkbox] : []) as CFArray; return .success
}
func AXUIElementCopyActionNames(_ element: AXUIElement,
                               _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("action_names")
    output.pointee = nil
    if NativeShadow.failActions && CFEqual(element, NativeShadow.splitter) { return .failure }
    output.pointee = (CFEqual(element, NativeShadow.checkbox) ? [kAXPressAction] : []) as CFArray; return .success
}
func AXUIElementIsAttributeSettable(_ element: AXUIElement, _ name: CFString,
                                  _ output: UnsafeMutablePointer<DarwinBoolean>) -> AXError {
    NativeShadow.record("settable"); output.pointee = DarwinBoolean(false); return .success
}
func AXUIElementGetPid(_ element: AXUIElement, _ output: UnsafeMutablePointer<pid_t>) -> AXError {
    preconditionFailure("unused legacy PID read blocked")
}
func AXUIElementSetAttributeValue(_ element: AXUIElement, _ name: CFString,
                                _ value: CFTypeRef) -> AXError {
    preconditionFailure("effect stub must never execute")
}
func AXUIElementPerformAction(_ element: AXUIElement, _ action: CFString) -> AXError {
    preconditionFailure("effect stub must never execute")
}
private func field(_ value: Any, _ name: String) -> Any? {
    Mirror(reflecting: value).children.first { $0.label == name }?.value
}
private func enumValue(_ value: Any?) -> String? {
    guard let value else { return nil }
    if let raw = value as? any RawRepresentable { return raw.rawValue as? String }
    let mirror = Mirror(reflecting: value)
    return mirror.displayStyle == .optional ? mirror.children.first.flatMap { enumValue($0.value) } : nil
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
    static var tasks: [ComputerTaskResult] = []
    static var ordering: [String] = []
    static func record(_ event: Event, attempt: Int = 0, code: Int? = nil) {}
    static func systemUIReadFailed(_ value: Any) { reads.append(value) }
    static func computerTaskFinished(_ value: Any) {
        if let result = value as? ComputerTaskResult { tasks.append(result) }
        ordering.append("terminal_event")
    }
}
@main struct OpaqueSplitterCausalChecks {
    static func main() {
        let source = SystemUIAXSource(now: { NativeShadow.now() })
        guard case .success(let offer) = source.offerWindowResult(deadline: 3) else { print("FAIL synthetic_offer"); exit(2) }
        guard case .success = source.authorizeWindowResult(offer.token, taskDeadline: 60, deadline: 3) else { print("FAIL synthetic_authorize"); exit(2) }
        NativeShadow.failActions = true
        guard let observation = source.observe(deadline: 3) else { print("FAIL causal_opaque_splitter_full_snapshot"); exit(1) }
        check(observation.ui.elements.count == 3, "complete_tree")
        let splitter = observation.ui.elements[1], checkbox = observation.ui.elements[2]
        guard case .system(let state) = splitter.state else { print("FAIL opaque_state"); exit(1) }
        check(splitter.role == .other && state.payload == .other, "opaque_other")
        check(field(state, "actionsKnown") as? Bool == false, "explicit_actions_unknown")
        check(state.support.isEmpty && state.capabilities.isEmpty, "opaque_zero_rights")
        check(state.object["actions_known"] as? Bool == false, "unknown_serialized")
        check(checkbox.role == .checkbox && checkbox.capabilities == [.press], "checkbox_unchanged")
        check(TrialLog.reads.isEmpty, "tolerated_splitter_not_fatal")
        print("PASS opaque splitter causal regression")
    }
}
