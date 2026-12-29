// Copyright 2026 Computer Use Agent contributors
import AppKit
import Foundation

@MainActor
private final class FixtureDelegate: NSObject, NSApplicationDelegate {
    private let config: GeneralLiveFixtureConfig
    private var window: NSWindow?

    init(config: GeneralLiveFixtureConfig) { self.config = config }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 720, height: 240),
            styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "Саманта — локальная проверка ввода"
        window.isReleasedWhenClosed = false
        let content = NSView()
        let values = [("first", config.first, "first seed"),
                      ("second", config.second, "second seed")]
        let ordered = config.reverse ? Array(values.reversed()) : values
        let rows: [[NSView]] = ordered.map { identifier, name, seed in
            let label = NSTextField(labelWithString: name)
            let field = NSSearchField(string: seed)
            field.setAccessibilityLabel(name)
            field.setAccessibilityIdentifier(identifier)
            field.recentsAutosaveName = nil
            field.maximumRecents = 0
            field.recentSearches = []
            field.searchMenuTemplate = nil
            field.sendsSearchStringImmediately = false
            field.sendsWholeSearchString = false
            field.target = nil
            field.action = nil
            field.widthAnchor.constraint(equalToConstant: 360).isActive = true
            return [label, field]
        }
        let grid = NSGridView(views: rows)
        grid.rowSpacing = 24
        grid.columnSpacing = 24
        grid.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(grid)
        NSLayoutConstraint.activate([
            grid.centerXAnchor.constraint(equalTo: content.centerXAnchor),
            grid.centerYAnchor.constraint(equalTo: content.centerYAnchor)
        ])
        window.contentView = content
        self.window = window
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

@main
private enum GeneralLiveFixture {
    @MainActor static func main() {
        let config: GeneralLiveFixtureConfig
        do {
            guard CommandLine.arguments.count == 2 else {
                throw GeneralLiveFixtureConfig.Error.invalid
            }
            config = try GeneralLiveFixtureConfig.load(CommandLine.arguments[1])
        } catch {
            fputs("fixture_invalid_input\n", stderr)
            exit(2)
        }
        let app = NSApplication.shared
        let delegate = FixtureDelegate(config: config)
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
        withExtendedLifetime(delegate) {}
    }
}
