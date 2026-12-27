import AppKit

final class ComputerPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

@MainActor
final class ComputerConfirmationView: NSView {
    @MainActor
    private final class Response: NSObject {
        weak var owner: ComputerConfirmationView?
        let generation: UUID
        init(owner: ComputerConfirmationView, generation: UUID) {
            self.owner = owner; self.generation = generation
        }
        @objc func accept() { owner?.respond(generation, accepted: true) }
        @objc func reject() { owner?.respond(generation, accepted: false) }
    }
    let document = NSTextView(frame: .zero)
    let scroll = NSScrollView(frame: NSRect(x: 20, y: 90, width: 540, height: 180))
    let statusLabel = NSTextField(labelWithString: "")
    let start = NSButton(title: "Начать", target: nil, action: nil)
    let stop = NSButton(title: "Стоп", target: nil, action: nil)
    let allow = NSButton(title: "Подтвердить", target: nil, action: nil)
    let deny = NSButton(title: "Отказать", target: nil, action: nil)
    private var callback: (@MainActor (UUID?) -> Void)?
    private var token: UUID?
    private var generation = UUID()
    private var response: Response?

    init() {
        super.init(frame: NSRect(x: 0, y: 0, width: 580, height: 300))
        scroll.hasVerticalScroller = true; scroll.hasHorizontalScroller = false
        scroll.autohidesScrollers = true
        document.isEditable = false; document.isSelectable = true; document.isRichText = false
        document.importsGraphics = false
        document.isHorizontallyResizable = false; document.isVerticallyResizable = true
        document.autoresizingMask = [.width]
        document.font = .systemFont(ofSize: 14)
        document.textContainerInset = NSSize(width: 6, height: 6)
        document.textContainer?.widthTracksTextView = true
        document.textContainer?.lineBreakMode = .byCharWrapping
        scroll.documentView = document; addSubview(scroll)
        statusLabel.frame = NSRect(x: 20, y: 65, width: 540, height: 20)
        addSubview(statusLabel)
        start.frame = NSRect(x: 20, y: 25, width: 110, height: 35)
        stop.frame = NSRect(x: 140, y: 25, width: 100, height: 35)
        allow.frame = NSRect(x: 260, y: 25, width: 145, height: 35)
        deny.frame = NSRect(x: 420, y: 25, width: 120, height: 35)
        for button in [start, stop, allow, deny] { addSubview(button) }
        retire()
        setDocument("Саманта. Общий Computer Use")
    }
    required init?(coder: NSCoder) { nil }

    private func setDocument(_ text: String) {
        document.string = text
        let viewport = scroll.contentSize
        document.minSize = NSSize(width: 0, height: viewport.height)
        document.maxSize = NSSize(width: CGFloat.greatestFiniteMagnitude,
                                  height: CGFloat.greatestFiniteMagnitude)
        document.setFrameSize(NSSize(width: viewport.width, height: viewport.height))
        document.textContainer?.containerSize = NSSize(
            width: max(1, viewport.width - 2 * document.textContainerInset.width),
            height: CGFloat.greatestFiniteMagnitude)
        if let container = document.textContainer, let layout = document.layoutManager {
            layout.ensureLayout(for: container)
            document.setFrameSize(NSSize(width: viewport.width,
                height: max(viewport.height, layout.usedRect(for: container).maxY +
                    2 * document.textContainerInset.height)))
        }
        document.scrollRangeToVisible(NSRange(location: 0, length: 0))
    }
    private func retire() {
        callback = nil; token = nil; response = nil
        allow.isHidden = true; allow.isEnabled = false; deny.isEnabled = false
    }
    func show(_ text: String, token: UUID,
              completion: @escaping @MainActor (UUID?) -> Void) {
        let request = UUID(); generation = request
        let previous = callback
        retire(); previous?(nil)
        // A callback may synchronously install a newer presentation.
        guard generation == request else { completion(nil); return }
        self.token = token; callback = completion
        let target = Response(owner: self, generation: request); response = target
        allow.target = target; allow.action = #selector(Response.accept)
        deny.target = target; deny.action = #selector(Response.reject)
        allow.isHidden = false; allow.isEnabled = true; deny.isEnabled = true
        statusLabel.stringValue = ""; setDocument(text)
    }
    private func respond(_ expected: UUID, accepted: Bool) {
        guard generation == expected, let token, let reply = callback else { return }
        generation = UUID(); retire()
        reply(accepted ? token : nil)
    }
    @objc func accept() { respond(generation, accepted: true) }
    @objc func reject() { respond(generation, accepted: false) }
    func cancel() {
        generation = UUID()
        let reply = callback; retire(); reply?(nil)
    }
    func status(_ text: String) {
        if callback != nil { statusLabel.stringValue = text }
        else { statusLabel.stringValue = ""; setDocument(text) }
    }
}
