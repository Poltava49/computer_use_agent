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
    case kAXRoleAttribute: output.pointee = kAXWindowRole as CFString
    case kAXTitleAttribute: output.pointee = "CANARY_WINDOW_TITLE" as CFString
    case kAXDescriptionAttribute: output.pointee = "CANARY_DESCRIPTION" as CFString
    case kAXEnabledAttribute, "AXVisible", kAXFocusedAttribute: output.pointee = kCFBooleanTrue
    default: output.pointee = nil; return .attributeUnsupported
    }
    return .success
}
func AXUIElementCopyAttributeNames(_ element: AXUIElement,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("attribute_names"); output.pointee = [] as CFArray; return .success
}
func AXUIElementGetAttributeValueCount(_ element: AXUIElement, _ name: CFString,
                                     _ count: UnsafeMutablePointer<CFIndex>) -> AXError {
    NativeShadow.record("children_count"); count.pointee = 0; return .success
}
func AXUIElementCopyAttributeValues(_ element: AXUIElement, _ name: CFString,
                                  _ index: CFIndex, _ count: CFIndex,
                                  _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("children_values"); output.pointee = [] as CFArray; return .success
}
func AXUIElementCopyActionNames(_ element: AXUIElement,
                               _ output: UnsafeMutablePointer<CFArray?>) -> AXError {
    NativeShadow.record("action_names")
    output.pointee = nil
    if NativeShadow.failActions { return .failure }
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
@MainActor private final class Scheduler: ComputerDeadlineScheduling {
    final class Token: ComputerDeadlineToken { func cancel() {} }
    func schedule(at deadline: TimeInterval, _ action: @escaping @MainActor () -> Void)
        -> any ComputerDeadlineToken { Token() }
}
@MainActor private final class Grant: ComputerWindowGrantPort {
    let offer = SystemUIWindowOffer(token: UUID(), application: "Synthetic", title: "Synthetic")
    func offerWindow(deadline: TimeInterval) async -> SystemUIWindowOffer? { offer }
    func authorizeWindow(_ token: UUID, taskDeadline: TimeInterval, deadline: TimeInterval) async -> Bool { token == offer.token }
    func cancel() {}
    func revoke() async {}
}
@MainActor private final class Execution: SystemUIExecutionPort {
    var locked = false
    var observes = 0
    func observe(deadline: TimeInterval) async -> SystemUIObservation? { observes += 1; return nil }
    func prepare(_ plan: SystemUIPlan, from: SystemUIObservation, deadline: TimeInterval) async -> UIProposal? { preconditionFailure("unexpected prepare") }
    func execute(_ confirmed: UIConfirmedAction, deadline: TimeInterval) async -> SystemUIExecution { preconditionFailure("unexpected execute") }
    func verify(_ condition: SystemUIPostcondition, from: SystemUIObservation, deadline: TimeInterval) async -> Bool? { preconditionFailure("unexpected verify") }
    func cancel() {}
    func revoke() async {}
}
@MainActor private final class Planner: ComputerPlanningPort {
    var busy = false
    var calls = 0
    func start(_ input: ComputerPlannerInput, completion: @escaping @MainActor (Result<Data, ComputerPlannerFailure>) -> Void) {
        calls += 1; preconditionFailure("model must not start before observation")
    }
    func stop(onIdle: @escaping @MainActor () -> Void) { onIdle() }
}
@MainActor private final class Presenter: ComputerUsePresenting {
    var messages: [String] = []
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) { completion(offer.token) }
    func status(_ text: String) { messages.append(text); TrialLog.ordering.append("presentation") }
    func request(_ proposal: UIProposal, deadline: TimeInterval, completion: @escaping @MainActor (UUID?) -> Void) { preconditionFailure("unexpected action confirmation") }
    func cancel() {}
}
@main struct ReadAndTaskCausalChecks {
    @MainActor static func main() async {
        guard CommandLine.arguments.count == 2 else { print("FAIL invalid_mode"); exit(2) }
        switch CommandLine.arguments[1] {
        case "read": readFailure()
        case "task": await taskFailure()
        default: print("FAIL invalid_mode"); exit(2)
        }
    }
    static func readFailure() {
        let source = SystemUIAXSource(now: { NativeShadow.now() })
        guard case .success(let offer) = source.offerWindowResult(deadline: 3) else { print("FAIL synthetic_offer"); exit(2) }
        guard case .success = source.authorizeWindowResult(offer.token, taskDeadline: 60, deadline: 3) else { print("FAIL synthetic_authorize"); exit(2) }
        NativeShadow.failActions = true
        NativeShadow.calls = []; NativeShadow.clockReads = 0
        let result = source.observe(deadline: 3)
        check(result == nil, "original_observe_nil")
        let evidence: [String: Any] = ["clock_reads": NativeShadow.clockReads, "ax_trace": NativeShadow.calls]
        let data = try! JSONSerialization.data(withJSONObject: evidence, options: [.sortedKeys])
        print(String(data: data, encoding: .utf8)!)
        check(TrialLog.reads.count == 1, "causal_missing_read_diagnostic")
        let diagnostic = TrialLog.reads[0]
        check(enumValue(field(diagnostic, "operation")) == "observe", "read_operation")
        check(enumValue(field(diagnostic, "stage")) == "node_actions", "read_stage")
        check(enumValue(field(diagnostic, "reason")) == "ax_error", "read_reason")
        check(integer(field(diagnostic, "axCode")) == Int(AXError.failure.rawValue), "read_ax_code")
        print("PASS read causal regression")
    }
    @MainActor static func taskFailure() async {
        let execution = Execution(), planner = Planner(), presenter = Presenter()
        let owner = ComputerUseOwner.compose(execution: execution, grant: Grant(),
            planner: planner, presenter: presenter, now: { 1 }, scheduler: Scheduler())
        owner.final("Саманта, проверь состояние")
        for _ in 0..<2000 {
            if !owner.busy { break }
            await Task.yield()
        }
        check(!owner.busy, "owner_cleanup_completed")
        check(execution.observes == 1 && planner.calls == 0, "original_owner_observation_branch")
        check(presenter.messages.last == "Это действие пока не поддерживается.", "original_owner_presentation")
        check(TrialLog.tasks.count == 1, "causal_missing_terminal_event")
        let result = TrialLog.tasks[0]
        check(result.status == .unsupported && result.reason == .unsupported && result.effect == .none, "terminal_original_result")
        check(result.planCount == 0 && result.actionCount == 0 && result.observationCount == 1, "terminal_counters")
        check(TrialLog.ordering.suffix(2).elementsEqual(["terminal_event", "presentation"]), "terminal_before_presentation")
        print("PASS task causal regression")
    }
}
