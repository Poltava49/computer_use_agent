import AppKit
import Foundation

private final class ComputerPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}

@MainActor
final class GeneralComputerApp: NSObject, NSApplicationDelegate, NSWindowDelegate, ComputerUsePresenting {
    private var owner: ComputerUseOwner?
    private let speech = TrialSpeech()
    private let panel = ComputerPanel(contentRect: NSRect(x: 0, y: 0, width: 580, height: 300),
        styleMask: [.titled, .closable, .nonactivatingPanel], backing: .buffered, defer: false)
    private let label = NSTextField(wrappingLabelWithString: "Саманта. Общий Computer Use")
    private var callback: (@MainActor (UUID?) -> Void)?
    private var token: UUID?
    private var attempt = 0
    private var speechGeneration = UUID()
    private var recording = false
    private var observers: [NSObjectProtocol] = []
    private var terminating = false
    private let start = NSButton(title: "Начать", target: nil, action: nil)
    private let allow = NSButton(title: "Подтвердить", target: nil, action: nil)

    func applicationDidFinishLaunching(_ notification: Notification) {
        panel.delegate = self; panel.isReleasedWhenClosed = false
        panel.title = "Саманта"; panel.level = .floating; panel.hidesOnDeactivate = false
        let content = NSView(frame: NSRect(x: 0, y: 0, width: 580, height: 300))
        label.frame = NSRect(x: 20, y: 90, width: 540, height: 180); content.addSubview(label)
        start.frame = NSRect(x: 20, y: 25, width: 110, height: 35)
        start.target = self; start.action = #selector(begin); content.addSubview(start)
        let stop = NSButton(title: "Стоп", target: self, action: #selector(stop))
        stop.frame = NSRect(x: 140, y: 25, width: 100, height: 35); content.addSubview(stop)
        allow.frame = NSRect(x: 260, y: 25, width: 145, height: 35)
        allow.target = self; allow.action = #selector(accept); allow.isHidden = true; content.addSubview(allow)
        let deny = NSButton(title: "Отказать", target: self, action: #selector(reject))
        deny.frame = NSRect(x: 420, y: 25, width: 120, height: 35); content.addSubview(deny)
        panel.contentView = content; panel.center(); panel.orderFrontRegardless()
        guard let resources = Bundle.main.resourceURL,
              let planner = CodexComputerPlanningPort(resources: resources) else {
            start.isEnabled = false
            status("Старт отключён: нужны внешний Python, codex_plan.py и установленный Codex с входом ChatGPT.")
            return
        }
        let executor = SystemUIExecutor(source: SystemUIAXSource())
        owner = ComputerUseOwner.compose(execution: executor, grant: executor,
            planner: planner, presenter: self)
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.sessionDidResignActiveNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                guard let owner = self else { return }
                Task { @MainActor in owner.stop() }
            })
        }
        status("Нажмите «Начать». Произнесите «Саманта» и поручение. Активное окно останется на месте.")
    }
    @objc private func begin() {
        guard let owner, !owner.busy, !recording else { return }
        attempt += 1; recording = true; start.isEnabled = false
        let generation = UUID(); speechGeneration = generation
        speech.start(deadline: ProcessInfo.processInfo.systemUptime + 60, attempt: attempt) { [weak self] event in
            Task { @MainActor in
                guard let self, self.speechGeneration == generation else { return }
                self.receive(event)
            }
        }
    }
    private func receive(_ event: TrialSpeech.Event) {
        switch event {
        case .partial(let text): owner?.partial(text)
        case .finalText(let text): recording = false; speechGeneration = UUID(); speech.stop(); owner?.final(text); start.isEnabled = !(owner?.busy ?? true)
        case .listening: status("Слушаю. Начните со слова «Саманта».")
        case .recognizing: status("Распознаю поручение…")
        case .failed: stop(); status("Не удалось распознать речь.")
        }
    }
    @objc private func stop() {
        recording = false; speechGeneration = UUID(); speech.stop(); owner?.stop(); cancel()
        status("Остановлено или ожидает завершения очистки.")
    }
    @objc private func accept() { let reply = callback; callback = nil; allow.isHidden = true; reply?(token) }
    @objc private func reject() { let reply = callback; callback = nil; allow.isHidden = true; reply?(nil) }
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        show("Приложение: \(offer.application)\nОкно: \(offer.title)\n\nПоручение и разрешённые данные интерфейса будут переданы OpenAI через Codex по текущему входу ChatGPT. Доступ только для этой команды, до 60 секунд.",
            token: offer.token, completion: completion)
    }
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        guard case .system(let action) = proposal.action else { completion(nil); return }
        let detail: String
        switch action {
        case .press: detail = "Нажать"
        case .replaceText(_, let text): detail = "Заменить текст на: \(text)"
        case .scroll(_, let direction): detail = "Прокрутить: \(direction.rawValue)"
        case .key(_, let key): detail = "Нажать клавишу: \(key.rawValue)"
        }
        let expected: String
        switch proposal.postcondition.system {
        case .expanded(_, let desired)?: expected = "Раскрыто: \(desired)"
        case .checked(_, let desired)?: expected = "Отмечено: \(desired)"
        case .textEquals(_, let text)?: expected = "Новое значение: \(text)"
        case .focusIs?: expected = "Проверить фокус на цели"
        case .visible?: expected = "Проверить видимость цели"
        case .absent?: expected = "Проверить отсутствие цели"
        case nil: completion(nil); return
        }
        show("\(detail)\nЦель: \(proposal.binding.original.name)\n\(expected)",
            token: proposal.token, completion: completion)
    }
    private func show(_ text: String, token: UUID,
                      completion: @escaping @MainActor (UUID?) -> Void) {
        cancel(); self.token = token; callback = completion
        allow.isHidden = false; label.stringValue = text; panel.orderFrontRegardless()
    }
    func cancel() { let reply = callback; callback = nil; token = nil; allow.isHidden = true; reply?(nil) }
    func status(_ text: String) {
        label.stringValue = text; start.isEnabled = !recording && (owner.map { !$0.busy } ?? false)
    }
    func windowWillClose(_ notification: Notification) { stop() }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard !terminating else { return .terminateLater }
        terminating = true; stop()
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { sender.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }
}
