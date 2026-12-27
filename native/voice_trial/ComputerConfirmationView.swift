import AppKit

final class ComputerPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

@MainActor
final class ComputerConfirmationView: NSView {
    let label = NSTextField(wrappingLabelWithString: "Саманта. Общий Computer Use")
    let start = NSButton(title: "Начать", target: nil, action: nil)
    let stop = NSButton(title: "Стоп", target: nil, action: nil)
    let allow = NSButton(title: "Подтвердить", target: nil, action: nil)
    let deny = NSButton(title: "Отказать", target: nil, action: nil)
    private var callback: (@MainActor (UUID?) -> Void)?
    private var token: UUID?

    init() {
        super.init(frame: NSRect(x: 0, y: 0, width: 580, height: 300))
        label.frame = NSRect(x: 20, y: 90, width: 540, height: 180)
        addSubview(label)
        start.frame = NSRect(x: 20, y: 25, width: 110, height: 35)
        stop.frame = NSRect(x: 140, y: 25, width: 100, height: 35)
        allow.frame = NSRect(x: 260, y: 25, width: 145, height: 35)
        deny.frame = NSRect(x: 420, y: 25, width: 120, height: 35)
        for button in [start, stop, allow, deny] { addSubview(button) }
        allow.target = self; allow.action = #selector(accept); allow.isHidden = true
        deny.target = self; deny.action = #selector(reject)
    }
    required init?(coder: NSCoder) { nil }

    func show(_ text: String, token: UUID,
              completion: @escaping @MainActor (UUID?) -> Void) {
        cancel(); self.token = token; callback = completion
        allow.isHidden = false; label.stringValue = text
    }
    @objc func accept() {
        let reply = callback; callback = nil; allow.isHidden = true; reply?(token)
    }
    @objc func reject() {
        let reply = callback; callback = nil; allow.isHidden = true; reply?(nil)
    }
    func cancel() {
        let reply = callback; callback = nil; token = nil; allow.isHidden = true; reply?(nil)
    }
    func status(_ text: String) { label.stringValue = text }
}
