import AppKit

struct BrowserTiming {
    let offeredAt: TimeInterval

    func humanMilliseconds(at time: TimeInterval) -> Int? {
        guard time.isFinite, time >= offeredAt, time - offeredAt <= 30 else { return nil }
        return Int(((time - offeredAt) * 1000).rounded())
    }
}

@MainActor
final class BrowserPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }

    convenience init(name: String, origin: String? = nil, confirm: NSButton, cancel: NSButton) {
        self.init(header: "Safari · Раскрыть кнопку?",
                  detail: (origin.map { $0 + "\n" } ?? "") + name,
                  confirm: confirm, cancel: cancel)
    }

    convenience init(documentOrigin: String, confirm: NSButton, cancel: NSButton) {
        self.init(header: "Safari · Разрешить чтение страницы?",
                  detail: documentOrigin + "\nТолько текущая страница и одна команда. "
                    + "Названия подходящих кнопок получит локальная модель. "
                    + "Действие потребует отдельного подтверждения.",
                  confirm: confirm, cancel: cancel)
    }

    private init(header: String, detail: String, confirm: NSButton, cancel: NSButton) {
        let title = NSTextField(labelWithString: header)
        title.font = .boldSystemFont(ofSize: 17)
        let label = NSTextField(wrappingLabelWithString: detail)
        label.widthAnchor.constraint(equalToConstant: 400).isActive = true
        label.lineBreakMode = .byCharWrapping
        label.maximumNumberOfLines = 0
        let buttons = NSStackView(views: [cancel, confirm])
        let content = NSStackView(views: [title, label, buttons])
        content.orientation = .vertical
        content.spacing = 14
        content.edgeInsets = NSEdgeInsets(top: 18, left: 18, bottom: 18, right: 18)
        super.init(contentRect: NSRect(origin: .zero, size: content.fittingSize),
                   styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        contentView = content
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        level = .floating
        collectionBehavior = [.moveToActiveSpace, .fullScreenAuxiliary]
        center()
    }
}
