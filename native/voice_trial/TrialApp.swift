import AppKit

private enum TrialTarget {
    case safari, calculator

    var title: String { self == .safari ? "Safari" : "Калькулятор" }
    var identifier: String { self == .safari ? "com.apple.Safari" : "com.apple.calculator" }
}

@MainActor
final class VoiceTrial: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let planner = TrialPlanner()
    private lazy var freeMode = NSButton(
        checkboxWithTitle: "Свободная речь · локальная модель",
        target: self, action: #selector(updateConsent)
    )
    private let consent = NSTextField(wrappingLabelWithString: "")
    private var usesPlanner = false
    private var proposal: (button: NSButton, generation: Int, target: TrialTarget)?
    private let buttons = NSStackView()
    private let speech = TrialSpeech()
    private let waves = WavePanel()
    private let status = NSTextField(wrappingLabelWithString: "Готова к голосовой пробе.")
    private lazy var startButton = NSButton(title: "Начать", target: self, action: #selector(start))
    private lazy var stopButton = NSButton(title: "Стоп", target: self, action: #selector(stop))
    private var window: NSWindow?
    private var recording = false
    private var launch = TrialLaunch()
    private var pending: (String, Bool)?
    private var classifier: Process?
    private var timeout: Timer?
    private var feedback = TrialFeedback()
    private let heard = NSTextField(wrappingLabelWithString: "")

    func applicationDidFinishLaunching(_ notification: Notification) {
        let view = NSView()
        let title = NSTextField(labelWithString: "Саманта")
        title.font = .systemFont(ofSize: 28, weight: .semibold)
        let example = NSTextField(labelWithString: "«Саманта, открой Safari»")
        example.font = .systemFont(ofSize: 19)
        stopButton.isEnabled = false
        startButton.keyEquivalent = "\r"
        stopButton.keyEquivalent = "\u{1b}"
        buttons.orientation = .horizontal
        buttons.addArrangedSubview(startButton)
        buttons.addArrangedSubview(stopButton)
        updateConsent()
        heard.textColor = .secondaryLabelColor
        heard.maximumNumberOfLines = 1
        heard.lineBreakMode = .byTruncatingTail
        heard.isHidden = true
        let content = NSStackView(views: [title, example, freeMode, consent, status, heard, buttons])
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 14
        content.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 28),
            content.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -28),
            consent.widthAnchor.constraint(equalToConstant: 414),
            status.widthAnchor.constraint(equalToConstant: 414),
            heard.widthAnchor.constraint(equalToConstant: 414),
            content.centerYAnchor.constraint(equalTo: view.centerYAnchor),
        ])
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 470, height: 405),
            styleMask: [.titled, .closable, .miniaturizable],
            backing: .buffered, defer: false
        )
        self.window = window
        window.delegate = self
        window.title = "Саманта · Голосовая проба"
        window.contentView = view
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        TrialLog.record(.appReady)
    }

    func windowWillClose(_ notification: Notification) {
        clearFeedback()
        stop()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if speech.retryBusy {
            stop()
            speech.awaitRetryExit { sender.reply(toApplicationShouldTerminate: true) }
            return .terminateLater
        }
        guard planner.busy else { return .terminateNow }
        stop()
        planner.stop { sender.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    func applicationWillTerminate(_ notification: Notification) {
        stop()
    }

    @objc private func updateConsent() {
        consent.stringValue = freeMode.state == .on
            ? "Попросите открыть Safari или Калькулятор. Подтвердите выбор перед запуском."
            : "Нажатие «Начать» разрешает открыть Safari по голосовой команде."
    }

    @objc private func start() {
        guard launch.deadline == nil, !launch.locked, !planner.busy, classifier == nil else { return }
        clearFeedback()
        usesPlanner = freeMode.state == .on
        freeMode.isEnabled = false
        launch.begin(now: ProcessInfo.processInfo.systemUptime)
        let expected = launch.generation
        guard let expiry = launch.deadline else { return }
        log(.started)
        status.stringValue = "Запрашиваю доступ к микрофону…"
        startButton.isEnabled = false
        stopButton.isEnabled = true
        timeout = Timer.scheduledTimer(withTimeInterval: 30, repeats: false) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self, self.launch.generation == expected else { return }
                self.expire()
            }
        }
        speech.start(deadline: expiry, attempt: expected) { [weak self] event in
            guard let self, self.active(expected) else { return }
            self.receive(event)
        }
    }

    private func active(_ expected: Int) -> Bool {
        guard launch.generation == expected, launch.deadline != nil else { return false }
        if launch.active(expected, now: ProcessInfo.processInfo.systemUptime) { return true }
        expire()
        return false
    }

    private func expire() {
        log(launch.sent ? .timedOutAfterRequest : .timedOut)
        finish(launch.sent ? "Результат открытия приложения неизвестен." : "Время пробы истекло.")
    }

    private func log(_ event: TrialLog.Event, code: Int? = nil) {
        TrialLog.record(event, attempt: launch.generation, code: code)
    }

    private func receive(_ event: TrialSpeech.Event) {
        switch event {
        case .listening:
            log(.listening)
            recording = true
            status.stringValue = "Произнесите команду."
        case .partial(let text):
            guard recording else { return }
            pending = (text, false)
            classifyNext()
        case .recognizing:
            hideWaves()
            pending = nil
            status.stringValue = "Распознаю команду…"
        case .finalText(let text):
            hideWaves()
            pending = (text, true)
            classifyNext()
        case .failed(let reason):
            finish(reason)
        }
    }

    private func hideWaves() {
        recording = false
        waves.setMode("hidden")
    }

    @objc private func stop() {
        guard launch.deadline != nil else { return }
        log(launch.sent ? .cancelledAfterRequest : .cancelled)
        finish(launch.sent ? "Запрос уже отправлен. Проверьте окно приложения." : "Проба остановлена.")
    }

    private func finish(_ message: String, requestCompleted: Bool = false) {
        launch.end(systemAcknowledged: requestCompleted)
        planner.stop { [weak self] in
            guard let self, self.launch.deadline == nil else { return }
            self.startButton.isEnabled = !self.launch.locked && self.classifier == nil
        }
        clearProposal()
        freeMode.isEnabled = !launch.locked
        timeout?.invalidate()
        timeout = nil
        speech.stop()
        hideWaves()
        pending = nil
        if let classifier, classifier.isRunning { classifier.terminate() }
        status.stringValue = message
        startButton.isEnabled = !launch.locked && !planner.busy && classifier == nil
        stopButton.isEnabled = false
    }

    private func classifyNext() {
        guard classifier == nil, let (text, final) = pending else { return }
        pending = nil
        let expected = launch.generation
        guard active(expected) else { return }
        guard text.unicodeScalars.count <= 256 else {
            if final {
                log(.inputTooLong)
                finish("Команда слишком длинная.")
            } else {
                waves.setMode("hidden")
            }
            return
        }
        guard let resources = Bundle.main.resourceURL,
              let pythonPath = try? String(contentsOf: resources.appendingPathComponent("python-path"), encoding: .utf8),
              pythonPath.hasPrefix("/"),
              let data = try? JSONSerialization.data(withJSONObject: ["text": text, "final": final]),
              data.count <= 4096 else {
            log(.classifierSetupFailed)
            finish("Не удалось проверить команду.")
            return
        }
        if final && usesPlanner {
            guard let request = TrialPlan.request(text) else {
                finish("Начните с «Саманта» и произнесите поручение.")
                return
            }
            status.stringValue = "Выбираю приложение…"
            log(.planning)
            planner.start(request) { [weak self] plan in
                guard let self, self.active(expected) else { return }
                self.present(plan, generation: expected)
            }
            return
        }
        let process = Process()
        let input = Pipe()
        let output = Pipe()
        process.executableURL = URL(fileURLWithPath: pythonPath)
        process.arguments = ["-I", "-B", resources.appendingPathComponent("classify.py").path]
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        process.terminationHandler = { [weak self] child in
            let bytes = (try? output.fileHandleForReading.read(upToCount: 10)) ?? Data()
            let answer = child.terminationStatus == 0 ? String(data: bytes, encoding: .utf8) : nil
            Task { @MainActor [weak self] in
                guard let self, self.classifier === child else { return }
                self.classifier = nil
                guard self.active(expected) else {
                    self.startButton.isEnabled = self.launch.deadline == nil && !self.launch.locked
                    return
                }
                if child.terminationStatus != 0 {
                    self.log(.classifierExitFailed, code: Int(child.terminationStatus))
                    self.finish("Проверка команды завершилась ошибкой.")
                    return
                }
                self.classified(answer, final: final, text: text)
            }
        }
        classifier = process
        do {
            try process.run()
        } catch {
            classifier = nil
            log(.classifierStartFailed, code: (error as NSError).code)
            finish("Не удалось запустить проверку команды.")
            return
        }
        do {
            try input.fileHandleForWriting.write(contentsOf: data)
            try input.fileHandleForWriting.close()
        } catch {
            log(.classifierInputFailed, code: (error as NSError).code)
            if !process.isRunning { classifier = nil }
            try? input.fileHandleForWriting.close()
            finish("Не удалось запустить проверку команды.")
        }
    }

    private func clearFeedback() {
        feedback.clear()
        heard.stringValue = ""
        heard.isHidden = true
    }

    private func classified(_ answer: String?, final: Bool, text: String) {
        switch (final, answer) {
        case (true, "accepted\n") where !usesPlanner:
            log(.commandAccepted)
            openApplication(.safari, generation: launch.generation)
        case (true, "rejected\n"):
            log(.commandRejected)
            let token = feedback.show(text, now: ProcessInfo.processInfo.systemUptime)
            heard.stringValue = feedback.message
            heard.isHidden = false
            finish("Повторите команду целиком, начиная со слова «Саманта».")
            DispatchQueue.main.asyncAfter(deadline: .now() + TrialFeedback.lifetime) { [weak self] in
                guard let self, self.feedback.expire(token, now: ProcessInfo.processInfo.systemUptime) else { return }
                self.clearFeedback()
            }
        case (false, "listen\n"), (false, "hidden\n"):
            if recording { waves.setMode(answer == "listen\n" ? "listen" : "hidden") }
            classifyNext()
        default:
            log(.classifierInvalidOutput)
            finish("Проверка команды завершилась ошибкой.")
        }
    }

    private func present(_ plan: TrialPlan?, generation: Int) {
        let target: TrialTarget
        switch plan {
        case .safari: target = .safari
        case .calculator: target = .calculator
        case .clarify:
            log(.clarification)
            finish("Уточните, какое приложение открыть, и повторите пробу.")
            return
        case .unsupported:
            log(.unsupported)
            finish("Сейчас можно открыть Safari или Калькулятор.")
            return
        case nil:
            log(.planningFailed)
            finish("Не удалось получить ответ локальной модели.")
            return
        }
        log(.proposed)
        let button = NSButton(title: "Открыть " + target.title, target: self, action: #selector(confirm(_:)))
        proposal = (button, generation, target)
        buttons.addArrangedSubview(button)
        status.stringValue = "Подтвердите выбор или нажмите «Стоп»."
    }

    private func clearProposal() {
        guard let proposal else { return }
        self.proposal = nil
        buttons.removeArrangedSubview(proposal.button)
        proposal.button.removeFromSuperview()
    }

    @objc private func confirm(_ sender: NSButton) {
        guard usesPlanner, let proposal, sender === proposal.button,
              active(proposal.generation) else { return }
        clearProposal()
        openApplication(proposal.target, generation: proposal.generation)
    }

    private func openApplication(_ target: TrialTarget, generation expected: Int) {
        guard active(expected), !launch.sent, !launch.locked else { return }
        let workspace = NSWorkspace.shared
        guard let url = workspace.urlForApplication(withBundleIdentifier: target.identifier),
              Bundle(url: url)?.bundleIdentifier == target.identifier else {
            log(target == .safari ? .safariMissing : .appMissing)
            finish("Приложение не найдено.")
            return
        }
        guard launch.submit(generation: expected, now: ProcessInfo.processInfo.systemUptime) else { return }
        status.stringValue = "Открываю " + target.title + "…"
        workspace.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration()) { app, error in
            DispatchQueue.main.async {
                guard self.active(expected), self.launch.sent else { return }
                if error == nil, app?.bundleIdentifier == target.identifier {
                    self.log(target == .safari ? .safariAcknowledged : .appAcknowledged)
                    self.finish("macOS обработала запрос. Проверьте окно приложения.", requestCompleted: true)
                } else {
                    self.log(target == .safari ? .safariUnconfirmed : .appUnconfirmed, code: error.map { ($0 as NSError).code })
                    self.finish("macOS не подтвердила запрос. Проверьте окно приложения.")
                }
            }
        }
        log(target == .safari ? .safariRequested : .appRequested)
    }
}

@main
struct TrialApp {
    @MainActor
    static func main() {
        TrialLog.record(.appStarted)
        let app = NSApplication.shared
        let trial = VoiceTrial()
        app.setActivationPolicy(.regular)
        app.delegate = trial
        withExtendedLifetime(trial) { app.run() }
    }
}
