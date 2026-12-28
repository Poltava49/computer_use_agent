import AppKit
import ApplicationServices
import OSLog

private enum TrialTarget {
    case safari, calculator

    var title: String { self == .safari ? "Safari" : "Калькулятор" }
    var identifier: String { self == .safari ? "com.apple.Safari" : "com.apple.calculator" }
}

@MainActor
final class VoiceTrial: NSObject, NSApplicationDelegate, NSWindowDelegate {
    // The owner supplies granted ports before enabling the general voice path.
    var computerCoordinator: ComputerUseCoordinator?
    private let planner = TrialPlanner()
    private lazy var mode: NSPopUpButton = {
        let selector = NSPopUpButton()
        selector.addItems(withTitles: ["Safari · проба", "Открыть приложение", "Черновик", "Свернуть окно", "Автоматически"])
        selector.target = self
        selector.action = #selector(updateConsent)
        return selector
    }()
    private var browserTrial = BrowserTrial(Array(CommandLine.arguments.dropFirst()))
    private var browserAction: BrowserAction?
    private var browserDocumentConsent: BrowserDocumentConsent?
    private var browserDocumentProposal: (button: NSButton, offer: BrowserDocumentOffer,
                                          generation: Int, panel: BrowserPanel)?
    private var browserOrigin: String?
    private var browserProposal: (button: NSButton, token: UUID, generation: Int,
                                  panel: BrowserPanel, timing: BrowserTiming)?
    private let windowAction = WindowAction()
    private var usesAuto = false
    private var usesWindow = false
    private var windowProposal: (button: NSButton, token: UUID, generation: Int)?
    private var windowTimer: Timer?
    private let draft = DraftField()
    private var usesDraft = false
    private var draftSession: DraftSession?
    private var draftProposal: (button: NSButton, token: UUID, generation: Int)?
    private var draftTimer: Timer?
    private var draftLocked = false
    private let previewScroll = NSScrollView()
    private let preview = NSTextView()
    private let example = NSTextField(labelWithString: "«Саманта, открой Safari»")
    private let consent = NSTextField(wrappingLabelWithString: "")
    private var usesPlanner = false
    private var proposal: (button: NSButton, generation: Int, target: TrialTarget)?
    private let buttons = NSStackView()
    private let speech = TrialSpeech()
    private let waves = WavePanel()
    private var wake = WakeSession()
    private var listeningItem: NSStatusItem?
    private lazy var waitButton = NSButton(
        title: "Ждать Саманту в фоне · до 20 проб", target: self, action: #selector(waitForWake)
    )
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
        example.font = .systemFont(ofSize: 19)
        stopButton.isEnabled = false
        startButton.keyEquivalent = "\r"
        stopButton.keyEquivalent = "\u{1b}"
        buttons.orientation = .horizontal
        buttons.addArrangedSubview(startButton)
        buttons.addArrangedSubview(stopButton)
        buttons.addArrangedSubview(waitButton)
        waitButton.toolTip = "Микрофон будет слушать в фоне локально. Стоп — в окне или строке меню."
        let notifications = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.sessionDidResignActiveNotification] {
            notifications.addObserver(self, selector: #selector(suspendWake(_:)), name: name, object: nil)
        }
        draft.scroll.translatesAutoresizingMaskIntoConstraints = false
        preview.isEditable = false
        preview.isRichText = false
        preview.isSelectable = true
        preview.isVerticallyResizable = true
        preview.isHorizontallyResizable = false
        preview.autoresizingMask = [.width]
        preview.textContainer?.widthTracksTextView = true
        preview.textContainer?.containerSize = NSSize(width: 560, height: CGFloat.greatestFiniteMagnitude)
        previewScroll.documentView = preview
        previewScroll.hasVerticalScroller = true
        previewScroll.borderType = .bezelBorder
        previewScroll.translatesAutoresizingMaskIntoConstraints = false
        previewScroll.isHidden = true
        let initial = VoiceMode.initial(Array(CommandLine.arguments.dropFirst()))
        mode.selectItem(at: initial.rawValue)
        mode.isHidden = initial == .automatic
        updateConsent()
        heard.textColor = .secondaryLabelColor
        heard.maximumNumberOfLines = 1
        heard.lineBreakMode = .byTruncatingTail
        heard.isHidden = true
        let content = NSStackView(views: [title, example, mode, consent, draft.scroll, previewScroll, status, heard, buttons])
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 12
        content.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(content)
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 28),
            content.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -28),
            consent.widthAnchor.constraint(equalToConstant: 414),
            status.widthAnchor.constraint(equalToConstant: 414),
            heard.widthAnchor.constraint(equalToConstant: 414),
            draft.scroll.widthAnchor.constraint(equalToConstant: 560),
            draft.scroll.heightAnchor.constraint(equalToConstant: 120),
            previewScroll.widthAnchor.constraint(equalToConstant: 560),
            previewScroll.heightAnchor.constraint(equalToConstant: 150),
            content.centerYAnchor.constraint(equalTo: view.centerYAnchor),
        ])
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 616, height: 760),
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
        draft.clear()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if let action = browserAction, action.busy {
            stop()
            action.stop { DispatchQueue.main.async { sender.reply(toApplicationShouldTerminate: true) } }
            return .terminateLater
        }
        if windowAction.busy {
            stop()
            guard windowAction.busy else { return .terminateNow }
            windowAction.stop {
                DispatchQueue.main.async { sender.reply(toApplicationShouldTerminate: true) }
            }
            return .terminateLater
        }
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

    @objc private func suspendWake(_ notification: Notification) {
        if wake.enabled || browserAction != nil { stop() }
    }

    @objc private func waitForWake() {
        guard browserTrial == .off, canStart, wake.begin(mode: mode.indexOfSelectedItem) else { return }
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        guard let button = item.button else {
            NSStatusBar.system.removeStatusItem(item)
            wake = WakeSession()
            status.stringValue = "Не удалось показать кнопку остановки."
            return
        }
        listeningItem = item
        button.title = "Саманта · Стоп"
        button.target = self
        button.action = #selector(stop)
        start()
    }

    @objc private func updateConsent() {
        waitButton.isHidden = browserTrial != .off || mode.indexOfSelectedItem <= 0
        draft.scroll.isHidden = ![2, VoiceMode.automatic.rawValue].contains(mode.indexOfSelectedItem)
        example.stringValue = mode.indexOfSelectedItem == 2
            ? "«Саманта, перенеси встречу на пятницу»"
            : "«Саманта, открой Safari»"
        if browserTrial != .off {
            draft.scroll.isHidden = true
            example.stringValue = "«Саманта, раскрой …»"
            let port: SystemBrowserPort?
            let description: String
            switch browserTrial {
            case .active:
                port = SystemBrowserPort(activeDocument: true)
                description = "После команды разрешите чтение текущей HTTPS-страницы. Разрешение действует только для одной команды."
            case .document(let url):
                port = SystemBrowserPort(allowedDocument: url)
                description = url.path
            default:
                port = nil
                description = ""
            }
            guard let port else {
                browserTrial = .invalid
                consent.stringValue = "Выберите --browser-active либо --browser-document с абсолютным путём к HTML. Режимы нельзя совмещать."
                startButton.isEnabled = false
                return
            }
            browserAction = BrowserAction(port: port)
            browserDocumentConsent = browserTrial == .active ? BrowserDocumentConsent(source: port) : nil
            consent.stringValue = "Нажмите «Начать», переключитесь в Safari и произнесите команду. Имена кнопок получит локальная модель. Проверьте предложение перед нажатием.\n" + description
            return
        }
        switch mode.indexOfSelectedItem {
        case VoiceMode.automatic.rawValue:
            consent.stringValue = "Попросите открыть или свернуть Safari или Калькулятор, либо изменить черновик ниже. Локальная модель получит текст черновика только для правки. Подтвердите действие."
        case 3:
            example.stringValue = "«Саманта, сверни Safari»"
            consent.stringValue = "Оставьте одно окно Safari или Калькулятора. Проверьте название приложения перед подтверждением."
        case 2:
            consent.stringValue = "Черновик хранится в этом окне. Локальная модель получит его текст и поручение. Проверьте предложение перед заменой."
        case 1:
            consent.stringValue = "Попросите открыть Safari или Калькулятор. Подтвердите выбор перед запуском."
        default:
            consent.stringValue = "Нажатие «Начать» разрешает открыть Safari по голосовой команде."
        }
    }

    private var canStart: Bool {
        browserTrial != .invalid && browserAction?.busy != true && browserAction?.locked != true &&
            browserDocumentConsent?.busy != true &&
            launch.deadline == nil && !launch.locked && !draftLocked && !windowAction.busy && !planner.busy && !speech.retryBusy && classifier == nil
    }

    @objc private func start() {
        guard canStart else { return }
        if browserAction != nil && !AXIsProcessTrusted() {
            log(.windowDenied)
            status.stringValue = "Разрешите Саманте «Универсальный доступ» в настройках macOS, затем снова нажмите «Начать»."
            let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
            _ = AXIsProcessTrustedWithOptions(options)
            return
        }
        clearFeedback()
        usesAuto = mode.indexOfSelectedItem == VoiceMode.automatic.rawValue
        usesPlanner = mode.indexOfSelectedItem != 0
        usesWindow = mode.indexOfSelectedItem == 3
        usesDraft = mode.indexOfSelectedItem == 2
        mode.isEnabled = false
        launch.begin(now: ProcessInfo.processInfo.systemUptime)
        let expected = launch.generation
        guard let expiry = launch.deadline else { return }
        log(.started)
        status.stringValue = "Запрашиваю доступ к микрофону…"
        startButton.isEnabled = false
        waitButton.isHidden = true
        stopButton.isEnabled = true
        timeout = Timer.scheduledTimer(withTimeInterval: 30, repeats: false) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self, self.launch.generation == expected else { return }
                self.expire()
            }
        }
        speech.start(deadline: expiry, attempt: expected, mayReplay: wake.mayReplay) { [weak self] event in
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
        if wake.canRotate && recording {
            finish("Сеанс ожидания завершён.", outcome: .silence)
            return
        }
        log(launch.sent ? .timedOutAfterRequest : .timedOut)
        finish(launch.sent ? "Результат открытия приложения неизвестен." : "Время пробы истекло.")
    }

    private func log(_ event: TrialLog.Event, code: Int? = nil) {
        if case .proposed = event, let ms = speech.responseMilliseconds() {
            let logger = Logger(subsystem: "org.computer-use-agent.samantha-voice-trial", category: "trial")
            logger.notice("event=voice_to_proposal ms=\(ms, privacy: .public)")
        }
        TrialLog.record(event, attempt: launch.generation, code: code)
    }

    private func receive(_ event: TrialSpeech.Event) {
        switch event {
        case .listening:
            log(.listening)
            recording = true
            wake.listening()
            status.stringValue = wake.enabled
                ? "Микрофон включён. Жду «Саманта» в фоне. Для отключения нажмите «Стоп»."
                : "Произнесите команду."
        case .partial(let text):
            guard recording else { return }
            if let computerCoordinator { computerCoordinator.partial(text); return }
            if wake.enabled {
                let addressed = wake.partial(text)
                waves.setMode(addressed ? "listen" : "hidden")
                status.stringValue = addressed ? "Слушаю поручение…" : "Микрофон включён. Жду «Саманта»."
                return
            }
            pending = (text, false)
            classifyNext()
        case .recognizing:
            hideWaves()
            pending = nil
            status.stringValue = "Распознаю команду…"
        case .finalText(let text):
            hideWaves()
            if let computerCoordinator { computerCoordinator.final(text); return }
            if wake.enabled {
                guard wake.accepts(text) else {
                    finish("Сеанс ожидания завершён.", outcome: .ignored)
                    return
                }
                window?.deminiaturize(nil)
                window?.makeKeyAndOrderFront(nil)
                NSApp.activate(ignoringOtherApps: true)
            }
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
        computerCoordinator?.cancel()
        guard launch.deadline != nil else { return }
        log(launch.sent ? .cancelledAfterRequest : .cancelled)
        finish(launch.sent ? "Запрос уже отправлен. Проверьте окно приложения." : "Проба остановлена.")
    }

    private func finish(_ message: String, requestCompleted: Bool = false,
                        outcome: WakeSession.Outcome = .stop) {
        browserDocumentProposal?.panel.orderOut(nil)
        browserDocumentProposal = nil
        browserOrigin = nil
        browserDocumentConsent?.stop { [weak self] in
            guard let self else { return }
            self.startButton.isEnabled = self.canStart
        }
        browserProposal?.panel.orderOut(nil)
        browserProposal = nil
        let browserUncertain = browserAction?.stop { [weak self] in
            guard let self else { return }
            self.startButton.isEnabled = self.canStart
        } == true
        let windowUncertain = windowAction.stop { [weak self] in
            guard let self else { return }
            self.startButton.isEnabled = self.canStart
        }
        let uncertain = browserUncertain || windowUncertain
        if uncertain { draftLocked = true }
        clearWindowProposal()
        launch.end(systemAcknowledged: requestCompleted)
        planner.stop { [weak self] in
            guard let self, self.launch.deadline == nil else { return }
            self.startButton.isEnabled = self.canStart
        }
        draftSession?.cancel()
        draftSession = nil
        clearDraftProposal()
        clearProposal()
        mode.isEnabled = !launch.locked && !draftLocked
        timeout?.invalidate()
        timeout = nil
        speech.stop()
        speech.awaitRetryExit { [weak self] in
            guard let self else { return }
            self.startButton.isEnabled = self.canStart
        }
        hideWaves()
        pending = nil
        if let classifier, classifier.isRunning { classifier.terminate() }
        status.stringValue = uncertain ? "Результат неизвестен. Проверьте окно и перезапустите Саманту." : message
        startButton.isEnabled = canStart
        stopButton.isEnabled = false
        if wake.advance(outcome, mode: mode.indexOfSelectedItem, available: canStart) {
            start()
        } else {
            if let listeningItem { NSStatusBar.system.removeStatusItem(listeningItem) }
            listeningItem = nil
            waitButton.isHidden = browserTrial != .off || mode.indexOfSelectedItem <= 0 || !mode.isEnabled
        }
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
              let python = TrialPython(resources: resources),
              let data = try? JSONSerialization.data(withJSONObject: ["text": text, "final": final]),
              data.count <= 4096 else {
            log(.classifierSetupFailed)
            finish("Не удалось проверить команду.")
            return
        }
        if final && usesPlanner {
            let request: String
            switch TrialPlan.entry(text) {
            case .success(let command): request = command
            case .failure(let reason):
                rejectRequest(text, reason: reason)
                return
            }
            if browserAction != nil {
                if browserTrial == .active { authorizeBrowserDocument(request, generation: expected) }
                else { planBrowser(request, generation: expected) }
                return
            }
            if usesAuto {
                planAuto(request, generation: expected)
                return
            }
            if usesWindow {
                planWindow(request, generation: expected)
                return
            }
            if usesDraft {
                planDraft(request, generation: expected)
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
        process.executableURL = python.executable
        process.arguments = python.arguments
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
                    self.startButton.isEnabled = self.canStart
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

    private func rejectRequest(_ text: String, reason: TrialPlan.Rejection?) {
        let message: String
        switch reason {
        case .wrongWake:
            log(.wrongWake)
            message = "Начните с отдельного слова «Саманта» и произнесите поручение."
        case .missingRequest:
            log(.missingRequest)
            message = "После «Саманта» произнесите поручение целиком."
        case nil:
            log(.commandRejected)
            message = "Повторите команду целиком, начиная со слова «Саманта»."
        }
        let token = feedback.show(text, now: ProcessInfo.processInfo.systemUptime)
        heard.stringValue = feedback.message
        heard.isHidden = false
        finish(message)
        DispatchQueue.main.asyncAfter(deadline: .now() + TrialFeedback.lifetime) { [weak self] in
            guard let self, self.feedback.expire(token, now: ProcessInfo.processInfo.systemUptime) else { return }
            self.clearFeedback()
        }
    }

    private func classified(_ answer: String?, final: Bool, text: String) {
        switch (final, answer) {
        case (true, "accepted\n") where !usesPlanner:
            log(.commandAccepted)
            openApplication(.safari, generation: launch.generation)
        case (true, "rejected\n"):
            rejectRequest(text, reason: nil)
        case (false, "listen\n"), (false, "hidden\n"):
            if recording { waves.setMode(answer == "listen\n" ? "listen" : "hidden") }
            classifyNext()
        default:
            log(.classifierInvalidOutput)
            finish("Проверка команды завершилась ошибкой.")
        }
    }

    private func authorizeBrowserDocument(_ request: String, generation: Int) {
        guard let browserDocumentConsent, let deadline = launch.deadline else { return }
        status.stringValue = "Проверяю источник активной страницы Safari…"
        browserDocumentConsent.begin(generation: generation, deadline: deadline, onOffer: { [weak self] offer in
            guard let self, self.active(generation) else { return }
            let confirm = NSButton(title: "Разрешить чтение", target: self,
                                   action: #selector(self.confirmBrowserDocument))
            let cancel = NSButton(title: "Отмена", target: self, action: #selector(self.stop))
            let panel = BrowserPanel(documentOrigin: offer.origin, confirm: confirm, cancel: cancel)
            self.browserDocumentProposal = (confirm, offer, generation, panel)
            panel.orderFrontRegardless()
            self.status.stringValue = "Разрешите чтение текущей страницы в панели над Safari."
        }, onReady: { [weak self] in
            guard let self, self.active(generation) else { return }
            self.planBrowser(request, generation: generation)
        }, onFailure: { [weak self] in
            guard let self, self.active(generation) else { return }
            self.finish("Не удалось разрешить чтение текущего HTTPS-документа Safari. Страница или окно могли измениться.")
        })
    }

    @objc private func confirmBrowserDocument(_ sender: NSButton) {
        guard let proposal = browserDocumentProposal, sender === proposal.button,
              active(proposal.generation) else { return }
        browserDocumentProposal = nil
        proposal.panel.orderOut(nil)
        browserOrigin = proposal.offer.origin
        browserDocumentConsent?.authorize(token: proposal.offer.token, generation: proposal.generation)
    }

    private func planBrowser(_ request: String, generation: Int) {
        guard let browserAction, let deadline = launch.deadline else { return }
        status.stringValue = "Проверяю кнопки Safari…"
        var rejection: BrowserDiagnostic?
        browserAction.begin(request, deadline: deadline, select: { [planner] input, completion in
            planner.startBrowser(input, deadline: deadline, completion: completion)
        }, onReject: { [weak self] diagnostic in
            guard let self, self.active(generation) else { return }
            rejection = diagnostic
            TrialLog.browserRejected(diagnostic, attempt: generation)
        }) { [weak self] result in
            guard let self else { return }
            // onReject and result are delivered synchronously on MainActor.
            // A delivered refusal has already passed the deadline check.
            if rejection != nil {
                guard self.launch.generation == generation, self.launch.deadline != nil else { return }
            } else {
                guard self.active(generation) else { return }
            }
            switch result {
            case .proposed(let token, let name):
                let confirm = NSButton(title: "Раскрыть", target: self, action: #selector(self.confirmBrowser))
                let cancel = NSButton(title: "Отмена", target: self, action: #selector(self.stop))
                let panel = BrowserPanel(name: name, origin: self.browserOrigin, confirm: confirm, cancel: cancel)
                panel.orderFrontRegardless()
                let timing = BrowserTiming(offeredAt: ProcessInfo.processInfo.systemUptime)
                self.browserProposal = (confirm, token, generation, panel, timing)
                self.log(.proposed)
                self.status.stringValue = "Подтвердите раскрытие в панели над Safari."
            case .verified: self.finish("Кнопка раскрыта.")
            case .clarify: self.finish("Уточните, какую кнопку раскрыть.")
            case .rejected: self.finish(rejection?.message ?? "Не удалось выбрать или проверить кнопку в активной вкладке Safari.")
            case .unknown: self.finish("Результат неизвестен. Проверьте Safari и перезапустите Саманту.")
            }
        }
    }

    @objc private func confirmBrowser(_ sender: NSButton) {
        guard let proposal = browserProposal, sender === proposal.button,
              active(proposal.generation) else { return }
        browserProposal = nil
        proposal.panel.orderOut(nil)
        if let ms = proposal.timing.humanMilliseconds(at: ProcessInfo.processInfo.systemUptime) {
            let logger = Logger(subsystem: "org.computer-use-agent.samantha-voice-trial", category: "trial")
            logger.notice("event=proposal_to_confirm ms=\(ms, privacy: .public)")
        }
        browserAction?.confirm(proposal.token)
    }

    private func planAuto(_ request: String, generation: Int) {
        let baseline = window.flatMap { draft.read(in: $0) }
        let revision = draft.revision
        status.stringValue = "Выбираю действие…"
        log(.planning)
        planner.startAuto(request) { [weak self] plan in
            guard let self, self.active(generation), self.usesAuto,
                  let deadline = self.launch.deadline else { return }
            switch plan {
            case .openSafari: self.present(.safari, generation: generation)
            case .openCalculator: self.present(.calculator, generation: generation)
            case .minimizeSafari, .minimizeCalculator:
                self.usesWindow = true
                self.prepareWindow(plan == .minimizeSafari ? .safari : .calculator,
                                   generation: generation, deadline: deadline)
            case .editDraft:
                guard let baseline, let window = self.window,
                      let current = self.draft.read(in: window), revision == self.draft.revision,
                      current.utf8.elementsEqual(baseline.utf8) else {
                    self.finish("Черновик недоступен или изменился. Повторите поручение.")
                    return
                }
                self.usesDraft = true
                self.planDraft(request, generation: generation)
            case .clarify:
                self.log(.clarification)
                self.finish("Уточните действие и цель.")
            case .unsupported:
                self.log(.unsupported)
                self.finish("Попросите об одном доступном действии.")
            case nil: self.present(nil, generation: generation)
            }
        }
    }

    private func planWindow(_ request: String, generation: Int) {
        log(.planning)
        status.stringValue = "Определяю, какое окно свернуть…"
        planner.startWindow(request) { [weak self] plan in
            guard let self, self.active(generation), let deadline = self.launch.deadline else { return }
            guard let plan else {
                self.finish("Не удалось получить ответ локальной модели.")
                return
            }
            switch plan {
            case .clarify: self.finish("Уточните, какое окно свернуть.")
            case .unsupported: self.finish("В этом режиме можно свернуть Safari или Калькулятор.")
            case .safari, .calculator:
                self.prepareWindow(plan, generation: generation, deadline: deadline)
            }
        }
    }

    private func prepareWindow(_ plan: WindowPlan, generation: Int, deadline: TimeInterval) {
        self.status.stringValue = "Проверяю окно…"
        self.windowAction.prepare(plan, generation: generation, deadline: deadline) { [weak self] result in
            guard let self, self.launch.generation == generation else { return }
            if case .unknown = result {
                self.unknownWindowResult()
                return
            }
            if case .verified = result {
                guard self.launch.active(generation, now: ProcessInfo.processInfo.systemUptime) else {
                    self.unknownWindowResult()
                    return
                }
            }
            guard self.active(generation) else { return }
            self.showWindowResult(result, plan: plan, generation: generation)
        }
    }

    private func unknownWindowResult() {
        draftLocked = true
        log(.windowUnknown)
        finish("Результат неизвестен. Проверьте окно и перезапустите Саманту.")
    }

    private func showWindowResult(_ result: WindowAction.Result, plan: WindowPlan, generation: Int) {
        switch result {
        case .proposed(let token):
            let button = NSButton(title: "Свернуть " + plan.title, target: self,
                                  action: #selector(confirmWindow(_:)))
            windowProposal = (button, token, generation)
            buttons.addArrangedSubview(button)
            log(.proposed)
            status.stringValue = "Подтвердите сворачивание окна или нажмите «Стоп»."
            windowTimer = Timer.scheduledTimer(withTimeInterval: 10, repeats: false) { [weak self] _ in
                Task { @MainActor [weak self] in
                    guard let self, self.windowProposal?.token == token else { return }
                    self.finish("Время подтверждения истекло.")
                }
            }
        case .denied:
            log(.windowDenied)
            finish("Разрешите Саманте доступ в настройках macOS → Конфиденциальность и безопасность → Универсальный доступ.")
        case .unavailable: finish("Оставьте одно обычное окно приложения " + plan.title + " и повторите.")
        case .stale: finish("Окно или условия изменились. Повторите поручение.")
        case .alreadyMinimized: finish("Окно уже свёрнуто.")
        case .verified:
            log(.windowVerified)
            finish("Проверено. Окно приложения " + plan.title + " свёрнуто.", outcome: .confirmed)
        case .unknown: unknownWindowResult()
        }
    }

    private func clearWindowProposal() {
        windowTimer?.invalidate()
        windowTimer = nil
        if let proposal = windowProposal {
            buttons.removeArrangedSubview(proposal.button)
            proposal.button.removeFromSuperview()
        }
        windowProposal = nil
    }

    @objc private func confirmWindow(_ sender: NSButton) {
        guard usesWindow, mode.indexOfSelectedItem == (usesAuto ? VoiceMode.automatic.rawValue : 3),
              let proposal = windowProposal,
              sender === proposal.button, active(proposal.generation) else { return }
        clearWindowProposal()
        status.stringValue = "Проверяю результат…"
        windowAction.confirm(proposal.token, generation: proposal.generation)
    }

    private func planDraft(_ request: String, generation: Int) {
        guard draftSession == nil, let window, let baseline = draft.read(in: window),
              let deadline = launch.deadline,
              let session = DraftSession(generation: generation, deadline: deadline,
                  window: window, field: draft.view, baseline: baseline, revision: draft.revision) else {
            finish("Черновик недоступен. Проверьте поле и повторите пробу.")
            return
        }
        draftSession = session
        status.stringValue = "Готовлю правку черновика…"
        log(.planning)
        planner.startDraft(request, baseline: baseline) { [weak self] plan in
            guard let self, self.active(generation), self.draftSession === session else { return }
            switch plan {
            case .replaceText(let text):
                guard let token = session.propose(text, now: ProcessInfo.processInfo.systemUptime) else {
                    self.finish("Предложение уже недействительно.")
                    return
                }
                self.preview.string = "Исходный текст:\n" + DraftPlan.preview(session.baseline)
                    + "\n\nНовый текст:\n" + DraftPlan.preview(text)
                self.previewScroll.isHidden = false
                let button = NSButton(title: "Заменить в черновике", target: self,
                                      action: #selector(self.confirmDraft(_:)))
                self.draftProposal = (button, token, generation)
                self.buttons.addArrangedSubview(button)
                self.log(.proposed)
                self.status.stringValue = "Проверьте оба текста и подтвердите замену."
                self.draftTimer = Timer.scheduledTimer(withTimeInterval: 10, repeats: false) { [weak self] _ in
                    Task { @MainActor [weak self] in
                        guard let self, self.draftProposal?.token == token,
                              self.launch.generation == generation else { return }
                        self.finish("Время подтверждения истекло. Черновик не изменён.")
                    }
                }
            case .clarify:
                self.log(.clarification)
                self.finish("Уточните правку черновика и повторите пробу.")
            case .unsupported:
                self.log(.unsupported)
                self.finish("В этом режиме можно изменить текст черновика.")
            case nil:
                self.log(.planningFailed)
                self.finish("Не удалось получить правку от локальной модели.")
            }
        }
    }

    private func clearDraftProposal() {
        draftTimer?.invalidate()
        draftTimer = nil
        if let proposal = draftProposal {
            buttons.removeArrangedSubview(proposal.button)
            proposal.button.removeFromSuperview()
        }
        draftProposal = nil
        preview.string = ""
        previewScroll.isHidden = true
    }

    @objc private func confirmDraft(_ sender: NSButton) {
        guard usesDraft, mode.indexOfSelectedItem == (usesAuto ? VoiceMode.automatic.rawValue : 2),
              let proposal = draftProposal,
              sender === proposal.button, active(proposal.generation), let session = draftSession,
              let window else { return }
        clearDraftProposal()
        let result = session.confirm(proposal.token, generation: launch.generation,
            window: window, field: draft.view, revision: draft.revision,
            now: { ProcessInfo.processInfo.systemUptime },
            read: { self.draft.read(in: window) }, write: { self.draft.write($0) })
        switch result {
        case .verified:
            log(.draftVerified)
            finish("Текст в черновике проверен.", outcome: .confirmed)
        case .alreadySet:
            log(.draftAlreadySet)
            finish("Текст уже совпадает. Запись не выполнялась.")
        case .rejected:
            log(.draftRejected)
            finish("Черновик или условия изменились. Подготовьте новое поручение.")
        case .unknown, .cancelledUnknown:
            draftLocked = true
            log(.draftUnknown)
            finish(result == .cancelledUnknown
                ? "Отменено. Результат замены неизвестен. Проверьте поле и перезапустите пробу."
                : "Результат замены неизвестен. Проверьте поле и перезапустите пробу.")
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
        let button = NSButton(title: "Открыть " + target.title, target: self, action: #selector(confirm(_:)))
        proposal = (button, generation, target)
        buttons.addArrangedSubview(button)
        log(.proposed)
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
                    self.finish("macOS обработала запрос. Проверьте окно приложения.", requestCompleted: true, outcome: .confirmed)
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
        switch ComputerAppMode.select(CommandLine.arguments) {
        case .invalid:
            FileHandle.standardError.write(Data("Несовместимые флаги общего Computer Use.\n".utf8))
            return
        case .general:
            let general = GeneralComputerApp()
            app.setActivationPolicy(.accessory)
            app.delegate = general
            withExtendedLifetime(general) { app.run() }
        case .legacy:
            let trial = VoiceTrial()
            app.setActivationPolicy(.regular)
            app.delegate = trial
            withExtendedLifetime(trial) { app.run() }
        }
    }
}
