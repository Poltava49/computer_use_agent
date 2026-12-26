// Copyright 2026 Computer Use Agent contributors

import AVFoundation
import Foundation
import Speech

// A tap already in flight can outlive removeTap. Close it before endAudio.
private final class TrialAudio {
    private let lock = NSLock()
    private var open = true
    let request = SFSpeechAudioBufferRecognitionRequest()
    private let replay: TrialReplay?

    init(format: AVAudioFormat, mayReplay: Bool) {
        replay = mayReplay ? TrialReplay(format: format) : nil
    }

    func takeRecording() -> AVAudioPCMBuffer? {
        lock.lock()
        defer { lock.unlock() }
        guard !open else { return nil }
        return replay?.take()
    }

    func append(_ buffer: AVAudioPCMBuffer, until deadline: TimeInterval) {
        lock.lock()
        defer { lock.unlock() }
        if open && ProcessInfo.processInfo.systemUptime < deadline {
            replay?.append(buffer)
            request.append(buffer)
        }
    }

    func close() {
        lock.lock()
        open = false
        lock.unlock()
    }
}

/// Single-owner, main-queue adapter. The owner supplies the whole-trial deadline.
final class TrialSpeech {
    enum Event {
        case listening
        case partial(String)
        case recognizing
        case finalText(String)
        case failed(String)
    }

    private var generation: UUID?
    private var mayReplay = true
    private var attempt = 0
    private var deadline: TimeInterval = 0
    private var emit: ((Event) -> Void)?
    private var recognizer: SFSpeechRecognizer?
    private var task: SFSpeechRecognitionTask?
    private var engine: AVAudioEngine?
    private var audio: TrialAudio?
    private var loggedEmptyPartial = false
    private var loggedNonemptyPartial = false
    private var pause = TrialPause()
    private let whisper = TrialWhisper()
    var retryBusy: Bool { whisper.busy }
    func awaitRetryExit(_ done: @escaping () -> Void) { whisper.stop(onExit: done) }
    private var retry = TrialRetry<AVAudioPCMBuffer>()

    func start(deadline: TimeInterval, attempt: Int, mayReplay: Bool = true, _ callback: @escaping (Event) -> Void) {
        dispatchPrecondition(condition: .onQueue(.main))
        guard generation == nil else { return }
        let id = UUID()
        generation = id
        self.deadline = deadline
        self.attempt = attempt
        self.mayReplay = mayReplay
        loggedEmptyPartial = false
        loggedNonemptyPartial = false
        emit = callback
        guard active(id) else { return }
        log(.speechPermissionRequested)
        SFSpeechRecognizer.requestAuthorization { [weak self] status in
            DispatchQueue.main.async {
                guard let self, self.active(id) else { return }
                guard status == .authorized else {
                    self.log(.speechPermissionDenied, code: status.rawValue)
                    self.complete(.failed("Разрешите распознавание речи в настройках macOS."))
                    return
                }
                self.authorizeMicrophone(id)
            }
        }
    }

    private func authorizeMicrophone(_ id: UUID) {
        guard let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "ru-RU")),
              recognizer.supportsOnDeviceRecognition else {
            log(.localSpeechUnsupported)
            complete(.failed("На этом Mac недоступно локальное распознавание русской речи."))
            return
        }
        self.recognizer = recognizer
        log(.microphonePermissionRequested)
        AVCaptureDevice.requestAccess(for: .audio) { [weak self] granted in
            DispatchQueue.main.async {
                guard let self, self.active(id) else { return }
                guard granted else {
                    self.log(.microphonePermissionDenied)
                    self.complete(.failed("Разрешите доступ к микрофону в настройках macOS."))
                    return
                }
                self.capture(id)
            }
        }
    }

    private func active(_ id: UUID) -> Bool {
        guard generation == id else { return false }
        guard ProcessInfo.processInfo.systemUptime < deadline else {
            complete(.failed("Время пробы истекло."))
            return false
        }
        return true
    }

    private func capture(_ id: UUID) {
        guard let recognizer, recognizer.supportsOnDeviceRecognition,
              recognizer.isAvailable, SFSpeechRecognizer.authorizationStatus() == .authorized,
              AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            log(.speechUnavailable)
            complete(.failed("Проверьте разрешения и доступность локального распознавания."))
            return
        }
        log(.audioStarting)
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.channelCount > 0, format.sampleRate > 0 else {
            log(.invalidAudioFormat)
            complete(.failed("Микрофон недоступен."))
            return
        }
        let audio = TrialAudio(format: format, mayReplay: mayReplay)
        recognize(audio.request, using: recognizer, id: id)
        self.audio = audio
        self.engine = engine
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { [deadline] buffer, _ in
            audio.append(buffer, until: deadline)
        }
        guard active(id) else { return }
        do {
            try engine.start()
            if active(id) { emit?(.listening) }
        } catch {
            log(.audioStartFailed, code: (error as NSError).code)
            complete(.failed("Не удалось включить микрофон."))
        }
    }

    private func recognize(
        _ request: SFSpeechAudioBufferRecognitionRequest, using recognizer: SFSpeechRecognizer,
        id: UUID
    ) {
        request.requiresOnDeviceRecognition = true
        request.shouldReportPartialResults = true
        request.contextualStrings = ["Саманта", "открой Safari", "открой Сафари", "калькулятор"]
        recognizer.queue = .main
        task = recognizer.recognitionTask(with: request) { [weak self] result, error in
            guard let self, self.active(id) else { return }
            guard error == nil, let result else {
                self.log(.speechFailed, code: error.map { ($0 as NSError).code })
                self.complete(.failed("Не удалось распознать речь. Повторите пробу."))
                return
            }
            self.receive(result, id: id)
        }
    }

    private func retryAfterPause() -> Bool {
        guard let recognizer else { return false }
        let allowed = recognizer.supportsOnDeviceRecognition && recognizer.isAvailable
            && SFSpeechRecognizer.authorizationStatus() == .authorized
            && AVCaptureDevice.authorizationStatus(for: .audio) == .authorized
        guard let recording = retry.take(allowed: allowed) else { return false }

        // Invalidate callbacks before cancellation. The outer attempt keeps its deadline.
        let id = UUID()
        generation = id
        task?.cancel()
        task = nil
        guard active(id) else { return true }
        log(.speechRetry)
        whisper.start(recording, deadline: deadline) { [weak self] text in
            guard let self, self.active(id) else { return }
            guard let text else {
                self.log(.whisperFailed)
                self.complete(.failed("Не удалось распознать речь локально. Повторите пробу."))
                return
            }
            self.log(.whisperFinal)
            self.log(.speechFinal)
            self.complete(.finalText(text))
        }
        return true
    }

    private func receive(_ result: SFSpeechRecognitionResult, id: UUID) {
        guard result.isFinal || engine != nil else { return }
        let text = result.bestTranscription.formattedString
        guard text.unicodeScalars.count <= 256 else {
            log(.inputTooLong)
            complete(.failed("Команда слишком длинная."))
            return
        }
        if result.isFinal {
            guard !TrialPause.isEmpty(text) else {
                log(.speechEmptyFinal)
                guard mayReplay else {
                    complete(.finalText(""))
                    return
                }
                if retryAfterPause() { return }
                complete(.failed("Распознаватель вернул пустой текст. Повторите пробу."))
                return
            }
            log(.speechFinal)
            complete(.finalText(text))
            return
        }
        guard let token = pause.armPartial(now: ProcessInfo.processInfo.systemUptime, partial: text) else {
            // Empty revisions can retract a previous wake without resetting the pause.
            if !mayReplay { emit?(.partial("")) }
            if !loggedEmptyPartial {
                log(.speechEmptyPartial)
                loggedEmptyPartial = true
            }
            return
        }
        if !loggedNonemptyPartial {
            log(.speechFirstPartial)
            loggedNonemptyPartial = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + pause.delay) { [weak self] in
            guard let self, self.active(id),
                  self.pause.consume(token, now: ProcessInfo.processInfo.systemUptime),
                  let audio = self.audio else { return }
            self.log(.pauseElapsed, code: Int(self.pause.delay * 1000))
            self.stopCapture()
            self.retry.paused(audio.takeRecording())
            audio.request.endAudio()
            if self.active(id) { self.emit?(.recognizing) }
        }
        emit?(.partial(text))
    }

    private func log(_ event: TrialLog.Event, code: Int? = nil) {
        TrialLog.record(event, attempt: attempt, code: code)
    }

    private func stopCapture() {
        pause.clear()
        audio?.close()
        engine?.stop()
        engine?.inputNode.removeTap(onBus: 0)
        engine = nil
        audio = nil
    }

    private func complete(_ event: Event) {
        let callback = emit
        stop()
        callback?(event)
    }

    func stop() {
        dispatchPrecondition(condition: .onQueue(.main))
        generation = nil
        whisper.stop()
        retry.clear()
        emit = nil
        stopCapture()
        task?.cancel()
        task = nil
        recognizer = nil
    }
}
