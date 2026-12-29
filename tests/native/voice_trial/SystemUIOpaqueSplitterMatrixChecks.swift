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
    static let scroll: CFString = "shadow-scroll" as CFString
    static var role = kAXSplitterRole
    static var status = AXError.failure
    static var viewport = false
    static var nested = false
    static var malformed = false
    static var optionalMissing = false
    static var knownPress = false
    static var time: TimeInterval = 1
    static var actionCalls = 0
    static func reset() {
        failActions = false; role = kAXSplitterRole; status = .failure
        viewport = false; nested = false; malformed = false; optionalMissing = false; knownPress = false
        time = 1; actionCalls = 0; TrialLog.reads = []
        NSWorkspace.shared.frontmostApplication = NSRunningApplication()
    }
    static func children(_ item: AXUIElement, _ name: String = kAXChildrenAttribute) -> [CFString] {
        if CFEqual(item, window) { return viewport ? [scroll] : nested ? [splitter] : [splitter, checkbox] }
        if nested && CFEqual(item, splitter) { return [checkbox] }
        if CFEqual(item, scroll) { return [splitter, checkbox] }
        return []
    }
    static var calls: [String] = []
    static var clockReads = 0
    static func now() -> TimeInterval { clockReads += 1; return time }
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
        let role = CFEqual(element, NativeShadow.splitter) ? NativeShadow.role : CFEqual(element, NativeShadow.checkbox) ? kAXCheckBoxRole : CFEqual(element, NativeShadow.scroll) ? kAXScrollAreaRole : kAXWindowRole
        output.pointee = role as CFString
    case kAXValueAttribute:
        if NativeShadow.malformed && CFEqual(element, NativeShadow.checkbox) { output.pointee = NSNumber(value: 2) }
        else { output.pointee = kCFBooleanFalse }
    case "AXVisible":
        if NativeShadow.optionalMissing || (NativeShadow.viewport && CFEqual(element, NativeShadow.splitter)) { output.pointee = nil; return .noValue }
        output.pointee = CFEqual(element, NativeShadow.checkbox) ? kCFBooleanFalse : kCFBooleanTrue
    case kAXTitleAttribute: output.pointee = "CANARY_WINDOW_TITLE" as CFString
    case kAXDescriptionAttribute: output.pointee = "CANARY_DESCRIPTION" as CFString
    case kAXEnabledAttribute, kAXFocusedAttribute:
        if NativeShadow.optionalMissing { output.pointee = nil; return .attributeUnsupported }
        output.pointee = kCFBooleanTrue
    default: output.pointee = nil; return .attributeUnsupported
    }
    return .success
}
func AXUIElementCopyAttributeNames(_ element: AXUIElement,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("attribute_names"); output.pointee = (NativeShadow.children(element).isEmpty ? [] : CFEqual(element, NativeShadow.scroll) ? [kAXChildrenAttribute, "AXVisibleChildren"] : [kAXChildrenAttribute]) as CFArray; return .success
}
func AXUIElementGetAttributeValueCount(_ element: AXUIElement, _ name: CFString,
                                     _ count: UnsafeMutablePointer<CFIndex>) -> AXError {
    NativeShadow.record("children_count"); count.pointee = NativeShadow.children(element, name as String).count; return .success
}
func AXUIElementCopyAttributeValues(_ element: AXUIElement, _ name: CFString,
                                  _ index: CFIndex, _ count: CFIndex,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("children_values"); output.pointee = NativeShadow.children(element, name as String) as CFArray; return .success
}
func AXUIElementCopyActionNames(_ element: AXUIElement,
                               _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("action_names")
    output.pointee = nil
    NativeShadow.actionCalls += 1
    if NativeShadow.failActions && CFEqual(element, NativeShadow.splitter) { return NativeShadow.status }
    output.pointee = (CFEqual(element, NativeShadow.checkbox) || (NativeShadow.knownPress && CFEqual(element, NativeShadow.splitter)) ? [kAXPressAction] : []) as CFArray; return .success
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
@main struct OpaqueSplitterMatrixChecks {
    static func source(failing: Bool = true) -> SystemUIAXSource {
        let source = SystemUIAXSource(now: { NativeShadow.now() })
        guard case .success(let offer) = source.offerWindowResult(deadline: 3) else { print("FAIL synthetic_offer"); exit(2) }
        guard case .success = source.authorizeWindowResult(offer.token, taskDeadline: 60, deadline: 3) else { print("FAIL synthetic_authorize"); exit(2) }
        NativeShadow.failActions = failing
        NativeShadow.actionCalls = 0
        return source
    }
    static func state(_ observation: SystemUIObservation, _ index: Int = 1) -> SystemUIState {
        guard case .system(let state) = observation.elements[index].state else { preconditionFailure() }
        return state
    }
    @MainActor static func main() {
        let roles = [kAXSplitterRole, kAXWindowRole, kAXButtonRole, kAXCheckBoxRole, kAXTextFieldRole, kAXTextAreaRole, kAXScrollAreaRole, kAXGroupRole]
        let errors: [AXError] = [.failure, .cannotComplete, .apiDisabled, .attributeUnsupported, .noValue, .invalidUIElement, .actionUnsupported, .illegalArgument]
        var cases = 0
        for role in roles {
            for status in errors {
                NativeShadow.reset(); NativeShadow.role = role; NativeShadow.status = status
                let source = source()
                let result = source.observe(deadline: 3)
                let allowed = role == kAXSplitterRole && status == .failure
                check((result != nil) == allowed, "role_status_boundary")
                check(NativeShadow.actionCalls == (allowed ? 3 : 2), "no_api_retry")
                check(TrialLog.reads.count == (allowed ? 0 : 1), "fatal_vs_opaque_diagnostic")
                cases += 1
            }
        }
        for status in [AXError.success, .notImplemented] {
            NativeShadow.reset(); NativeShadow.status = status
            let source = source(); let result = source.observe(deadline: 3)
            check(result != nil && state(result!).actionsKnown, "known_success_notimplemented")
            cases += 1
        }
        NativeShadow.reset(); NativeShadow.knownPress = true
        let knownSource = source(failing: false)
        let known = knownSource.observe(deadline: 3)!
        check(state(known).payload == .pressable && known.elements[1].capabilities == [.press], "known_splitter_press")
        cases += 1
        NativeShadow.reset(); NativeShadow.nested = true
        let nestedSource = source(); let nested = nestedSource.observe(deadline: 3)!
        check(nested.elements.count == 3 && nested.elements[2].role == .checkbox && nested.elements[2].capabilities == [.press], "opaque_subtree_preserved")
        cases += 1
        NativeShadow.reset(); NativeShadow.viewport = true
        let viewportSource = source(); let viewport = viewportSource.observe(deadline: 3)!
        check(viewport.elements.count == 4 && state(viewport, 2).visible == true, "clone_visible_children")
        check(!state(viewport, 2).actionsKnown && viewport.elements[2].capabilities.isEmpty, "clone_preserves_unknown")
        cases += 1
        NativeShadow.reset(); NativeShadow.optionalMissing = true
        let optionalSource = source(); let optional = optionalSource.observe(deadline: 3)!
        check(!state(optional).actionsKnown && state(optional).focused == nil && state(optional).visible == nil, "optional_fields_stay_optional")
        cases += 1
        NativeShadow.reset(); NativeShadow.malformed = true
        let malformedSource = source()
        check(malformedSource.observe(deadline: 3) == nil, "opaque_does_not_hide_required_failure")
        check(TrialLog.reads.count == 1 && enumValue(field(TrialLog.reads[0], "stage")) == "checkbox", "later_first_fatal")
        cases += 1
        NativeShadow.reset()
        let opaqueSource = source(); let opaque = opaqueSource.observe(deadline: 3)!
        let ref = opaque.elements[1].ref, goal = opaque.elements[2].ref
        let plan = SystemUIPlan(snapshotID: opaque.snapshotID, contextRef: opaque.contextRef,
            action: .press(targetRef: ref), postcondition: .checked(targetRef: goal, desired: true))!
        check(!plan.valid(in: opaque), "opaque_plan_invalid")
        check(UIProposal(observation: opaque, plan: plan, deadline: 3, permit: ActionPermit()) == nil, "opaque_proposal_rejected")
        check(opaqueSource.prepare(plan: plan, from: opaque, deadline: 3) == nil, "opaque_prepare_rejected")
        check(opaqueSource.verify(.absent(targetRef: ref), from: opaque, deadline: 3) == false, "opaque_retained_not_absent")
        cases += 3
        NativeShadow.failActions = false; NativeShadow.knownPress = true
        let oldBinding = UIBinding(snapshotID: opaque.snapshotID, original: opaque.elements[1], contextRef: opaque.contextRef)
        if case .stale = opaqueSource.read(oldBinding, deadline: 3) {} else { check(false, "opaque_to_known_old_binding_stale") }
        let refreshed = opaqueSource.observe(deadline: 3)!
        check(state(refreshed).actionsKnown && state(refreshed).payload == .pressable, "opaque_to_known_refresh")
        check(state(opaque) != state(refreshed), "opaque_to_known_state_changes")
        cases += 1
        NativeShadow.reset(); NativeShadow.knownPress = true
        let sendSource = source(failing: false); let before = sendSource.observe(deadline: 3)!
        let sendPlan = SystemUIPlan(snapshotID: before.snapshotID, contextRef: before.contextRef,
            action: .press(targetRef: before.elements[1].ref), postcondition: .visible(targetRef: before.elements[2].ref))!
        let permit = ActionPermit()
        let proposal = UIProposal(observation: before, plan: sendPlan, deadline: 3, permit: permit)!
        let confirmed = proposal.consume(proposal.token)!
        NativeShadow.failActions = true
        if case .notSent = sendSource.send(confirmed, claim: { preconditionFailure("claim blocked") }) {} else { check(false, "opaque_send_rejected") }
        cases += 1
        NativeShadow.reset(); let revokedSource = source(); _ = revokedSource.observe(deadline: 3)!
        revokedSource.revoke(); check(revokedSource.observe(deadline: 3) == nil, "revoked_stays_denied")
        cases += 1
        NativeShadow.reset(); let expiredSource = source(); NativeShadow.time = 4
        check(expiredSource.observe(deadline: 3) == nil, "deadline_stays_fatal")
        cases += 1
        print("PASS opaque splitter matrix cases=\(cases)")
    }
}
