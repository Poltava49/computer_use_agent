// Copyright 2026 Computer Use Agent contributors
// Explicit live fixture. Compiling this file never opens the test window.
import AppKit
import CoreFoundation
import Darwin

struct Configuration {
    let nonce: String
    let stateURL: URL

    init?(_ arguments: [String]) {
        guard arguments.count == 5,
              arguments[1] == "--nonce",
              UUID(uuidString: arguments[2]) != nil,
              arguments[3] == "--state-file",
              arguments[4].hasPrefix("/") else { return nil }
        nonce = arguments[2]
        stateURL = URL(fileURLWithPath: arguments[4])
    }
}

final class CheckboxView: NSView {
    private var checked = false
    private var writes = 0
    private let stateURL: URL

    init(nonce: String, stateURL: URL) {
        self.stateURL = stateURL
        super.init(frame: NSRect(x: 0, y: 0, width: 360, height: 140))
        setAccessibilityIdentifier(nonce + ":checkbox")
    }

    func publishInitialState() { saveState() }

    required init?(coder: NSCoder) { nil }

    override func isAccessibilityElement() -> Bool { true }
    override func isAccessibilityEnabled() -> Bool { true }
    override func accessibilityWindow() -> Any? { window }
    override func accessibilityRole() -> NSAccessibility.Role? { .checkBox }
    override func accessibilityLabel() -> String? { "Test checkbox" }
    override func accessibilityParent() -> Any? { window }
    override func accessibilityChildren() -> [Any]? { [] }
    override func accessibilityValue() -> Any? { NSNumber(value: checked ? 1 : 0) }

    override func isAccessibilitySelectorAllowed(_ selector: Selector) -> Bool {
        if selector == #selector(setAccessibilityValue(_:)) { return true }
        return super.isAccessibilitySelectorAllowed(selector)
    }

    override func setAccessibilityValue(_ value: Any?) {
        writes += 1
        if let number = value as? NSNumber {
            let object = number as CFTypeRef
            let boolean = CFGetTypeID(object) == CFBooleanGetTypeID()
            let integer = CFGetTypeID(object) == CFNumberGetTypeID()
                && !CFNumberIsFloatType(unsafeBitCast(number, to: CFNumber.self))
            if (boolean || integer) && (number == 0 || number == 1) {
                checked = number.boolValue
            }
        }
        saveState()
        needsDisplay = true
        NSAccessibility.post(element: self, notification: .valueChanged)
    }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        let text = checked ? "Checkbox: ON" : "Checkbox: OFF"
        text.draw(at: NSPoint(x: 30, y: 60), withAttributes: [
            .font: NSFont.systemFont(ofSize: 24),
            .foregroundColor: NSColor.labelColor,
        ])
    }

    private func saveState() {
        do {
            let data = try JSONSerialization.data(withJSONObject: [
                "checked": checked, "writes": writes,
            ])
            try data.write(to: stateURL, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600],
                                                  ofItemAtPath: stateURL.path)
        } catch {
            // Fail closed; do not expose the supplied path or underlying error.
            fputs("fixture_state_error\n", stderr)
            exit(1)
        }
    }
}

final class FixtureWindow: NSWindow {
    override func accessibilityChildren() -> [Any]? {
        guard let contentView else { return [] }
        return [contentView]
    }
}

final class ApplicationDelegate: NSObject, NSApplicationDelegate {
    private let configuration: Configuration
    private var testWindow: FixtureWindow?

    init(configuration: Configuration) { self.configuration = configuration }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = FixtureWindow(
            contentRect: NSRect(x: 200, y: 200, width: 360, height: 140),
            styleMask: [.titled, .closable], backing: .buffered, defer: false
        )
        window.title = "Computer Use Agent test fixture"
        window.setAccessibilityIdentifier(configuration.nonce + ":window")
        let checkbox = CheckboxView(nonce: configuration.nonce,
                                    stateURL: configuration.stateURL)
        window.contentView = checkbox
        window.isReleasedWhenClosed = false
        testWindow = window
        window.makeKeyAndOrderFront(nil)
        window.contentView?.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        // Publish readiness on the next AppKit turn, after AX hierarchy setup.
        DispatchQueue.main.async { checkbox.publishInitialState() }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

guard let configuration = Configuration(CommandLine.arguments) else {
    fputs("fixture_invalid_arguments\n", stderr)
    exit(2)
}
// Atomic replacement files inherit private permissions from their creation.
umask(0o077)
let application = NSApplication.shared
let delegate = ApplicationDelegate(configuration: configuration)
application.delegate = delegate
application.setActivationPolicy(.regular)
application.run()
