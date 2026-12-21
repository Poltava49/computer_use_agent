// Copyright 2026 Computer Use Agent contributors
// A standalone, unmarked window for separately authorized read-only AX checks.
import AppKit
import Darwin

final class Counter {
    let url: URL
    private var writes = 0

    init(url: URL) { self.url = url }

    func record() { writes += 1; publish() }

    func publish() {
        do {
            let data = try JSONSerialization.data(withJSONObject: ["writes": writes])
            try data.write(to: url, options: .atomic)
        } catch {
            fputs("fixture_state_error\n", stderr)
            exit(1)
        }
    }
}

final class FixtureButton: NSButton {
    var counter: Counter?
    override func setAccessibilityValue(_ value: Any?) { counter?.record() }
    override func accessibilityPerformPress() -> Bool {
        counter?.record()
        return false
    }
}

final class FixtureField: NSTextField {
    var counter: Counter?
    override func setAccessibilityValue(_ value: Any?) { counter?.record() }
}

final class FixtureGroup: NSView {
    override func isAccessibilityElement() -> Bool { true }
    override func accessibilityRole() -> NSAccessibility.Role? { .group }
    override func accessibilityChildren() -> [Any]? { subviews }
    override func accessibilityParent() -> Any? { window }
}

final class FixtureWindow: NSWindow {
    override func accessibilityChildren() -> [Any]? {
        guard let contentView else { return [] }
        return [contentView]
    }
}

final class Delegate: NSObject, NSApplicationDelegate {
    let counter: Counter
    var retainedWindow: FixtureWindow?

    init(counter: Counter) { self.counter = counter }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = FixtureWindow(
            contentRect: NSRect(x: 200, y: 200, width: 400, height: 220),
            styleMask: [.titled, .closable], backing: .buffered, defer: false
        )
        window.title = "PRIVATE_WINDOW_TITLE"
        let group = FixtureGroup(frame: NSRect(x: 0, y: 0, width: 400, height: 220))
        let button = FixtureButton(frame: NSRect(x: 30, y: 150, width: 320, height: 30))
        button.title = "PRIVATE_BUTTON_LABEL"
        button.counter = counter
        let field = FixtureField(frame: NSRect(x: 30, y: 100, width: 320, height: 30))
        field.stringValue = "PRIVATE_FIELD_CONTENT"
        field.counter = counter
        let checkbox = FixtureButton(frame: NSRect(x: 30, y: 50, width: 320, height: 30))
        checkbox.setButtonType(.switch)
        checkbox.title = "PRIVATE_CHECKBOX_LABEL"
        checkbox.counter = counter
        for view in [button, field, checkbox] { group.addSubview(view) }
        window.contentView = group
        window.isReleasedWhenClosed = false
        retainedWindow = window
        window.makeKeyAndOrderFront(nil)
        window.contentView?.layoutSubtreeIfNeeded()
        window.displayIfNeeded()
        DispatchQueue.main.async { self.counter.publish() }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

let arguments = CommandLine.arguments
guard arguments.count == 3, arguments[1] == "--state-file",
      arguments[2].hasPrefix("/") else {
    fputs("fixture_invalid_arguments\n", stderr)
    exit(2)
}
umask(0o077)
let application = NSApplication.shared
let delegate = Delegate(counter: Counter(url: URL(fileURLWithPath: arguments[2])))
application.delegate = delegate
application.setActivationPolicy(.regular)
application.run()
