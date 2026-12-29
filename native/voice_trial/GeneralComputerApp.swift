import AppKit
import Foundation

@MainActor
final class GeneralComputerApp: NSObject, NSApplicationDelegate, NSWindowDelegate, ComputerUsePresenting {
    private var owner: ComputerUseOwner?
    private let speech = TrialSpeech()
    private let panel = ComputerPanel(contentRect: NSRect(x: 0, y: 0, width: 580, height: 300),
        styleMask: [.titled, .closable, .nonactivatingPanel], backing: .buffered, defer: false)
    private let content = ComputerConfirmationView()
    private let latency = VoiceLatencyProbe()
    private var latencyGeneration: UInt64 = 0
    private var attempt = 0
    private var speechGeneration = UUID()
    private var recording = false
    private var observers: [NSObjectProtocol] = []
    private var terminating = false
    private var voiceStart: VoiceStartController?
    private var start: NSButton { content.start }

    func applicationDidFinishLaunching(_ notification: Notification) {
        panel.delegate = self; panel.isReleasedWhenClosed = false
        panel.title = "Саманта"; panel.level = .floating; panel.hidesOnDeactivate = false
        start.target = self; start.action = #selector(begin)
        content.stop.target = self; content.stop.action = #selector(stop)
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
        let shortcut = VoiceStartController(registration: SystemVoiceHotKey(api: .native()),
            phase: { [weak self] in
                guard let self, !self.terminating, let owner = self.owner else { return .unavailable }
                if self.recording { return .recording }
                return owner.busy ? .busy : .idle
            }, start: { [weak self] in
                self?.panel.orderFrontRegardless(); self?.begin()
            }, stop: { [weak self] in self?.stop() })
        voiceStart = shortcut
        let shortcutAvailability = shortcut.activate()
        let center = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.sessionDidResignActiveNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                guard let owner = self else { return }
                Task { @MainActor in owner.voiceStart?.suspend(); owner.stop() }
            })
        }
        for name in [NSWorkspace.didWakeNotification, NSWorkspace.sessionDidBecomeActiveNotification] {
            observers.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                guard let owner = self else { return }
                Task { @MainActor in owner.voiceStart?.resume() }
            })
        }
        if shortcutAvailability == .ready {
            status("Нажмите ⌃⌥Space или «Начать». Произнесите «Саманта» и поручение. Повторное нажатие остановит задачу.")
        } else {
            status("Сочетание ⌃⌥Space недоступно. Нажмите «Начать» и произнесите «Саманта» и поручение.")
        }
    }
    @objc private func begin() {
        guard !terminating, let owner, !owner.busy, !recording else { return }
        attempt += 1; latencyGeneration = latency.begin(attempt: attempt); recording = true; start.isEnabled = false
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
        case .finalText(let text): recording = false; speechGeneration = UUID(); speech.stop(); latency.finalReceived(generation: latencyGeneration); owner?.final(text); start.isEnabled = !(owner?.busy ?? true)
        case .listening: status("Слушаю. Начните со слова «Саманта».")
        case .recognizing: status("Распознаю поручение…")
        case .failed: stop(); status("Не удалось распознать речь.")
        }
    }
    @objc private func stop() {
        latency.invalidate()
        recording = false; speechGeneration = UUID(); speech.stop(); owner?.stop(); cancel()
        status("Остановлено или ожидает завершения очистки.")
    }
    func consent(_ offer: SystemUIWindowOffer, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        let generation = latencyGeneration
        var replied = false
        show(ComputerPresentationText.grant(offer), token: offer.token) { [weak self] value in
            replied = true
            self?.latency.consentReplied(generation: generation)
            completion(value)
        }
        if !replied { latency.consentShown(generation: generation) }
    }
    func request(_ proposal: UIProposal, deadline: TimeInterval,
                 completion: @escaping @MainActor (UUID?) -> Void) {
        guard let text = ComputerPresentationText.proposal(proposal) else { completion(nil); return }
        let generation = latencyGeneration
        show(text, token: proposal.token, completion: completion)
        if let evidence = latency.firstProposal(generation: generation) {
            TrialLog.voiceLatency(evidence)
        }
    }
    private func show(_ text: String, token: UUID,
                      completion: @escaping @MainActor (UUID?) -> Void) {
        content.show(text, token: token, completion: completion); panel.orderFrontRegardless()
    }
    func cancel() { latency.invalidate(); content.cancel() }
    func status(_ text: String) {
        content.status(text); start.isEnabled = !recording && (owner.map { !$0.busy } ?? false)
    }
    func windowWillClose(_ notification: Notification) { stop() }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard !terminating else { return .terminateLater }
        terminating = true; voiceStart?.shutdown(); stop()
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { sender.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }
}
