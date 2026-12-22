// Copyright 2026 Computer Use Agent contributors
// Explicit manual fixture with independent counters for both controls.
import AppKit
import CoreFoundation
import Darwin

final class State {
    let url: URL
    var checked = [false, false]
    private var writes = [0, 0]
    private var forbidden = 0

    init(url: URL) { self.url = url }

    func set(_ value: Any?, index: Int) {
        writes[index] += 1
        if let number = value as? NSNumber {
            let object = number as CFTypeRef
            let boolean = CFGetTypeID(object) == CFBooleanGetTypeID()
            let integer = CFGetTypeID(object) == CFNumberGetTypeID()
                && !CFNumberIsFloatType(unsafeBitCast(number, to: CFNumber.self))
            if (boolean || integer) && (number == 0 || number == 1) {
                checked[index] = number.boolValue
            }
        }
        publish()
    }

    func attemptedPress() { forbidden += 1; publish() }

    func publish() {
        do {
            let data = try JSONSerialization.data(withJSONObject: [
                "selected_checked": checked[0], "sibling_checked": checked[1],
                "selected_writes": writes[0], "sibling_writes": writes[1],
                "forbidden_actions": forbidden,
            ])
            try data.write(to: url, options: .atomic)
        } catch {
            fputs("fixture_state_error\n", stderr)
            exit(1)
        }
    }
}

final class Checkbox: NSView {
    let state: State
    let index: Int

    init(state: State, index: Int) {
        self.state = state
        self.index = index
        super.init(frame: NSRect(x: 20, y: 120 - index * 60, width: 350, height: 45))
    }

    required init?(coder: NSCoder) { nil }
    override func isAccessibilityElement() -> Bool { true }
    override func isAccessibilityEnabled() -> Bool { true }
    override func accessibilityRole() -> NSAccessibility.Role? { .checkBox }
    override func accessibilityParent() -> Any? { superview }
    override func accessibilityWindow() -> Any? { window }
    override func accessibilityChildren() -> [Any]? { [] }
    override func accessibilityLabel() -> String? { "PRIVATE_LABEL" }
    override func accessibilityValue() -> Any? { NSNumber(value: state.checked[index] ? 1 : 0) }
    override func isAccessibilitySelectorAllowed(_ selector: Selector) -> Bool {
        if selector == #selector(setAccessibilityValue(_:)) { return true }
        return super.isAccessibilitySelectorAllowed(selector)
    }
    override func setAccessibilityValue(_ value: Any?) {
        state.set(value, index: index)
        needsDisplay = true
        NSAccessibility.post(element: self, notification: .valueChanged)
    }
    override func accessibilityPerformPress() -> Bool {
        state.attemptedPress()
        return false
    }
    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        let text = "Checkbox \(index): \(state.checked[index] ? "ON" : "OFF")"
        text.draw(at: NSPoint(x: 10, y: 10), withAttributes: [
            .font: NSFont.systemFont(ofSize: 20),
            .foregroundColor: NSColor.labelColor,
        ])
    }
}

final class Group: NSView {
    override func isAccessibilityElement() -> Bool { true }
    override func accessibilityRole() -> NSAccessibility.Role? { .group }
    override func accessibilityChildren() -> [Any]? { subviews }
    override func accessibilityParent() -> Any? { window }
    override func accessibilityWindow() -> Any? { window }
}

final class FixtureWindow: NSWindow {
    override func accessibilityChildren() -> [Any]? {
        guard let contentView else { return [] }
        return [contentView]
    }
}

final class Delegate: NSObject, NSApplicationDelegate {
    let state: State
    var retainedWindow: FixtureWindow?
    init(state: State) { self.state = state }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = FixtureWindow(
            contentRect: NSRect(x: 200, y: 200, width: 400, height: 220),
            styleMask: [.titled, .closable], backing: .buffered, defer: false
        )
        window.title = "PRIVATE_WINDOW_TITLE"
        let group = Group(frame: NSRect(x: 0, y: 0, width: 400, height: 220))
        group.addSubview(Checkbox(state: state, index: 0))
        group.addSubview(Checkbox(state: state, index: 1))
        window.contentView = group
        window.isReleasedWhenClosed = false
        retainedWindow = window
        window.makeKeyAndOrderFront(nil)
        group.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        DispatchQueue.main.async { self.state.publish() }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

let arguments = CommandLine.arguments
guard arguments.count == 3, arguments[1] == "--state-file", arguments[2].hasPrefix("/") else {
    fputs("fixture_invalid_arguments\n", stderr)
    exit(2)
}
umask(0o077)
let application = NSApplication.shared
let delegate = Delegate(state: State(url: URL(fileURLWithPath: arguments[2])))
application.delegate = delegate
application.setActivationPolicy(.regular)
application.run()
