// Copyright 2026 Computer Use Agent contributors

import AVFoundation
import Foundation
import Speech

// A tap already in flight can outlive removeTap. Close it before endAudio.
private final class TrialAudio {
    private let lock = NSLock()
    private var open = true
    let request = SFSpeechAudioBufferRecognitionRequest()

    func append(_ buffer: AVAudioPCMBuffer, until deadline: TimeInterval) {
        lock.lock()
        defer { lock.unlock() }
        if open && ProcessInfo.processInfo.systemUptime < deadline {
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
    private var deadline: TimeInterval = 0
    private var emit: ((Event) -> Void)?
    private var recognizer: SFSpeechRecognizer?
    private var task: SFSpeechRecognitionTask?
    private var engine: AVAudioEngine?
    private var audio: TrialAudio?
    private var pause = TrialPause()

    func start(deadline: TimeInterval, _ callback: @escaping (Event) -> Void) {
        dispatchPrecondition(condition: .onQueue(.main))
        guard generation == nil else { return }
        let id = UUID()
        generation = id
        self.deadline = deadline
        emit = callback
        guard active(id) else { return }
        SFSpeechRecognizer.requestAuthorization { [weak self] status in
            DispatchQueue.main.async {
                guard let self, self.active(id) else { return }
                guard status == .authorized else {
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
            complete(.failed("На этом Mac недоступно локальное распознавание русской речи."))
            return
        }
        self.recognizer = recognizer
        AVCaptureDevice.requestAccess(for: .audio) { [weak self] granted in
            DispatchQueue.main.async {
                guard let self, self.active(id) else { return }
                guard granted else {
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
            complete(.failed("Проверьте разрешения и доступность локального распознавания."))
            return
        }
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let format = input.outputFormat(forBus: 0)
        guard format.channelCount > 0, format.sampleRate > 0 else {
            complete(.failed("Микрофон недоступен."))
            return
        }
        let audio = TrialAudio()
        audio.request.requiresOnDeviceRecognition = true
        audio.request.shouldReportPartialResults = true
        audio.request.contextualStrings = ["Саманта", "открой Safari", "открой Сафари"]
        recognizer.queue = .main
        task = recognizer.recognitionTask(with: audio.request) { [weak self] result, error in
            guard let self, self.active(id) else { return }
            guard error == nil, let result else {
                self.complete(.failed("Не удалось распознать речь. Повторите пробу."))
                return
            }
            self.receive(result, id: id)
        }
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
            complete(.failed("Не удалось включить микрофон."))
        }
    }

    private func receive(_ result: SFSpeechRecognitionResult, id: UUID) {
        guard result.isFinal || engine != nil else { return }
        let text = result.bestTranscription.formattedString
        guard text.unicodeScalars.count <= 256 else {
            complete(.failed("Команда слишком длинная."))
            return
        }
        if result.isFinal {
            complete(.finalText(text))
            return
        }
        let token = pause.arm(now: ProcessInfo.processInfo.systemUptime, partial: text)
        DispatchQueue.main.asyncAfter(deadline: .now() + pause.delay) { [weak self] in
            guard let self, self.active(id),
                  self.pause.consume(token, now: ProcessInfo.processInfo.systemUptime),
                  let audio = self.audio else { return }
            self.stopCapture()
            audio.request.endAudio()
            if self.active(id) { self.emit?(.recognizing) }
        }
        emit?(.partial(text))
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
        emit = nil
        stopCapture()
        task?.cancel()
        task = nil
        recognizer = nil
    }
}
