import AppKit

@MainActor
final class VoiceTrial: NSObject, NSApplicationDelegate, NSWindowDelegate {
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
        let consent = NSTextField(wrappingLabelWithString: "Нажатие «Начать» разрешает открыть Safari по голосовой команде.")
        let buttons = NSStackView(views: [startButton, stopButton])
        heard.textColor = .secondaryLabelColor
        heard.maximumNumberOfLines = 1
        heard.lineBreakMode = .byTruncatingTail
        heard.isHidden = true
        let content = NSStackView(views: [title, example, consent, status, heard, buttons])
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 14
        content.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 28),
            content.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -28),
            heard.widthAnchor.constraint(equalToConstant: 414),
            content.centerYAnchor.constraint(equalTo: view.centerYAnchor),
        ])
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 470, height: 325),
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
    }

    func windowWillClose(_ notification: Notification) {
        clearFeedback()
        stop()
        NSApp.terminate(nil)
    }

    func applicationWillTerminate(_ notification: Notification) {
        stop()
    }

    @objc private func start() {
        guard launch.deadline == nil, !launch.locked, classifier == nil else { return }
        clearFeedback()
        launch.begin(now: ProcessInfo.processInfo.systemUptime)
        let expected = launch.generation
        guard let expiry = launch.deadline else { return }
        status.stringValue = "Запрашиваю доступ к микрофону…"
        startButton.isEnabled = false
        stopButton.isEnabled = true
        timeout = Timer.scheduledTimer(withTimeInterval: 30, repeats: false) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self, self.launch.generation == expected else { return }
                self.finish(self.launch.sent ? "Результат открытия Safari неизвестен." : "Время пробы истекло.")
            }
        }
        speech.start(deadline: expiry) { [weak self] event in
            guard let self, self.active(expected) else { return }
            self.receive(event)
        }
    }

    private func active(_ expected: Int) -> Bool {
        guard launch.generation == expected, launch.deadline != nil else { return false }
        if launch.active(expected, now: ProcessInfo.processInfo.systemUptime) { return true }
        finish(launch.sent ? "Результат открытия Safari неизвестен." : "Время пробы истекло.")
        return false
    }

    private func receive(_ event: TrialSpeech.Event) {
        switch event {
        case .listening:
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
        finish(launch.sent ? "Запрос уже отправлен. Проверьте Safari." : "Проба остановлена.")
    }

    private func finish(_ message: String, requestCompleted: Bool = false) {
        launch.end(systemAcknowledged: requestCompleted)
        timeout?.invalidate()
        timeout = nil
        speech.stop()
        hideWaves()
        pending = nil
        if let classifier, classifier.isRunning { classifier.terminate() }
        status.stringValue = message
        startButton.isEnabled = !launch.locked && classifier == nil
        stopButton.isEnabled = false
    }

    private func classifyNext() {
        guard classifier == nil, let (text, final) = pending else { return }
        pending = nil
        let expected = launch.generation
        guard active(expected) else { return }
        guard text.unicodeScalars.count <= 256 else {
            if final { finish("Команда слишком длинная.") }
            else { waves.setMode("hidden") }
            return
        }
        guard let resources = Bundle.main.resourceURL,
              let pythonPath = try? String(contentsOf: resources.appendingPathComponent("python-path"), encoding: .utf8),
              pythonPath.hasPrefix("/"),
              let data = try? JSONSerialization.data(withJSONObject: ["text": text, "final": final]),
              data.count <= 4096 else {
            finish("Не удалось проверить команду.")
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
                self.classified(answer, final: final, text: text)
            }
        }
        classifier = process
        do {
            try process.run()
            try input.fileHandleForWriting.write(contentsOf: data)
            try input.fileHandleForWriting.close()
        } catch {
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
        case (true, "accepted\n"):
            openSafari()
        case (true, "rejected\n"):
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
            finish("Проверка команды завершилась ошибкой.")
        }
    }

    private func openSafari() {
        let expected = launch.generation
        guard active(expected), !launch.sent, !launch.locked else { return }
        let workspace = NSWorkspace.shared
        guard let url = workspace.urlForApplication(withBundleIdentifier: "com.apple.Safari"),
              Bundle(url: url)?.bundleIdentifier == "com.apple.Safari" else {
            finish("Safari не найден.")
            return
        }
        guard launch.submit(generation: expected, now: ProcessInfo.processInfo.systemUptime) else { return }
        status.stringValue = "Открываю Safari…"
        workspace.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration()) { app, error in
            DispatchQueue.main.async {
                guard self.active(expected), self.launch.sent else { return }
                if error == nil, app?.bundleIdentifier == "com.apple.Safari" {
                    self.finish("macOS обработала запрос. Проверьте окно Safari.", requestCompleted: true)
                } else {
                    self.finish("macOS не подтвердила запрос. Проверьте Safari.")
                }
            }
        }
    }
}

@main
struct TrialApp {
    @MainActor
    static func main() {
        let app = NSApplication.shared
        let trial = VoiceTrial()
        app.setActivationPolicy(.regular)
        app.delegate = trial
        withExtendedLifetime(trial) { app.run() }
    }
}
