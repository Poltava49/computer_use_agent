// Copyright 2026 Computer Use Agent contributors
import AppKit
import Foundation

private final class ScrollFixtureDocument: NSView {
    override var isFlipped: Bool { true }
}

@MainActor
private final class ScrollFixtureDelegate: NSObject, NSApplicationDelegate {
    private let config: GeneralLiveFixtureConfig
    private var window: NSWindow?

    init(config: GeneralLiveFixtureConfig) { self.config = config }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 680, height: 240),
            styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Саманта — локальная проверка прокрутки"
        window.isReleasedWhenClosed = false
        let scroll = NSScrollView(frame: NSRect(x: 0, y: 0, width: 680, height: 240))
        scroll.borderType = .noBorder
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = false
        scroll.autohidesScrollers = false
        let document = ScrollFixtureDocument(frame: NSRect(x: 0, y: 0, width: 680, height: 1000))
        let label = NSTextField(labelWithString: config.first)
        label.frame = NSRect(x: 20, y: 4, width: 500, height: 18)
        let field = NSSearchField(frame: NSRect(x: 20, y: 24, width: 500, height: 28))
        field.stringValue = "first seed"
        field.setAccessibilityLabel(config.first)
        field.setAccessibilityIdentifier("scroll-input")
        field.recentsAutosaveName = nil
        field.maximumRecents = 0
        field.recentSearches = []
        field.searchMenuTemplate = nil
        field.sendsSearchStringImmediately = false
        field.sendsWholeSearchString = false
        field.target = nil
        field.action = nil
        let checkbox = NSButton(checkboxWithTitle: config.second, target: nil, action: nil)
        checkbox.frame = NSRect(x: 20, y: 850, width: 500, height: 28)
        checkbox.state = .off
        checkbox.setAccessibilityLabel(config.second)
        checkbox.setAccessibilityIdentifier("scroll-target")
        document.addSubview(label); document.addSubview(field); document.addSubview(checkbox)
        scroll.documentView = document
        window.contentView = scroll
        scroll.tile()
        scroll.layoutSubtreeIfNeeded()
        scroll.contentView.scroll(to: .zero)
        scroll.reflectScrolledClipView(scroll.contentView)
        self.window = window
        window.center(); window.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@main
private enum ScrollLiveFixture {
    @MainActor static func main() {
        let config: GeneralLiveFixtureConfig
        do {
            guard CommandLine.arguments.count == 2 else { throw GeneralLiveFixtureConfig.Error.invalid }
            config = try GeneralLiveFixtureConfig.load(CommandLine.arguments[1])
        } catch {
            fputs("fixture_invalid_input\n", stderr)
            exit(2)
        }
        let app = NSApplication.shared
        let delegate = ScrollFixtureDelegate(config: config)
        app.delegate = delegate; app.setActivationPolicy(.regular); app.run()
        withExtendedLifetime(delegate) {}
    }
}
