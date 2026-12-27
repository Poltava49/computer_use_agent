#!/bin/sh
# Exercise production target/current reads without importing Accessibility or opening a GUI.
set -eu
cd "$(dirname "$0")/../../.."
mkdir -p build/active-cache
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
src="${1:-.}/native/voice_trial"
cat >"$tmp/BindingChecks.swift" <<'SWIFT'
import Foundation

private typealias AXUIElement = NSString
private let kAXTitleAttribute = "title", kAXDescriptionAttribute = "description"
private let kAXRoleAttribute = "role", kAXExpandedAttribute = "expanded"
private let kAXEnabledAttribute = "enabled", kAXButtonRole = "button", kAXPressAction = "press"

private enum AXError { case success, attributeUnsupported, noValue, cannotComplete, notImplemented }
private final class Application: NSObject { let isTerminated = false }

private final class Binding {
    var lastFailure: BrowserReason?
    let document: URL? = nil
    let now: TimeInterval = 1, expiry: TimeInterval = 31
    let item: AXUIElement = "item", window: AXUIElement = "window", area: AXUIElement = "area"
    let owner = Application()
    let ref = UUID().uuidString
    var retained: (Application, AXUIElement, AXUIElement)? { (owner, window, area) }
    var targets: [String: AXUIElement] { [ref: item] }
    var titleStatus: AXError = .success
    var expanded = false

    func budget(_ item: AXUIElement, _ deadline: TimeInterval) -> Bool { now < deadline }
    func context(_ deadline: TimeInterval) -> (Application, AXUIElement, AXUIElement, [AXUIElement], [AXUIElement])? {
        (owner, window, area, [item], [window, area])
    }
    func sameContext(_ app: Application, _ window: AXUIElement, _ area: AXUIElement,
                     _ path: [AXUIElement], _ deadline: TimeInterval) -> Bool { true }
    func AXUIElementCopyActionNames(_ item: AXUIElement, _ output: inout CFArray?) -> AXError {
        output = [kAXPressAction] as CFArray
        return .success
    }
    func AXUIElementCopyAttributeValue(_ item: AXUIElement, _ key: CFString,
                                       _ output: inout CFTypeRef?) -> AXError {
        switch key as String {
        case kAXRoleAttribute: output = kAXButtonRole as NSString
        case kAXTitleAttribute:
            if titleStatus != .success { return titleStatus }
            output = "Fixture" as NSString
        case kAXDescriptionAttribute: output = "Fixture" as NSString
        case kAXEnabledAttribute: output = kCFBooleanTrue
        case kAXExpandedAttribute: output = expanded ? kCFBooleanTrue : kCFBooleanFalse
        default: fatalError()
        }
        return .success
    }
SWIFT
# Keep the real AX status classification, title fallback and final validation.
sed -n -e '/^    private func fail</,/^    }/p' \
       -e '/^    private func value(/,/^    }/p' \
       -e '/^    private func boolean(/,/^    }/p' \
       -e '/^    private func target(/,/^    }/p' \
       -e '/^    func current(targetRef:/,/^    }/p' \
       "$src/SystemBrowserPort.swift" >>"$tmp/BindingChecks.swift"
cat >>"$tmp/BindingChecks.swift" <<'SWIFT'
}
@main struct BindingChecks {
    static func main() {
        var failures = 0
        for expanded in [false, true] {
            for status in [AXError.success, .attributeUnsupported, .noValue, .cannotComplete] {
                let source = Binding()
                source.titleStatus = status
                source.expanded = expanded
                let result = source.current(targetRef: source.ref, deadline: 31)
                if status == .cannotComplete {
                    if result != nil { failures += 1 }
                    precondition(source.lastFailure == .treeOrAXReadFailed)
                } else {
                    precondition(result?.name == "Fixture" && result?.expanded == expanded)
                }
            }
        }
        print("Incomplete AX title reads accepted: \(failures)")
        if failures > 0 { exit(1) }
    }
}
SWIFT
swiftc -warnings-as-errors -module-cache-path "$PWD/build/active-cache" \
    "$src/BrowserDiagnostic.swift" "$src/BrowserObservation.swift" "$src/SystemUIContracts.swift" \
    "$tmp/BindingChecks.swift" -o "$tmp/checks"
"$tmp/checks"
