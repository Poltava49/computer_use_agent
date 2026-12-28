import AVFoundation
import Darwin
import Foundation

/// One offline transcription. The owner calls start and stop on the main queue.
final class TrialWhisper {
    private let control = DispatchQueue(label: "voice.whisper.control")
    private var running: Process?
    private final class Cancellation {
        private let lock = NSLock()
        private var stopped = false
        var cancelled: Bool { lock.withLock { stopped } }
        func cancel() { lock.withLock { stopped = true } }
    }
    private var cancellation = Cancellation()
    private var onShutdown: (() -> Void)?
    var busy: Bool { running != nil }
    private let directory: URL

    init(directory: URL = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".local/share/cua/whisper-1.9.6")) {
        self.directory = directory
    }

    static func transcript(_ data: Data) -> String? {
        guard data.count <= 4096, let raw = String(data: data, encoding: .utf8) else { return nil }
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, text.unicodeScalars.count <= 256,
              text.rangeOfCharacter(from: .controlCharacters) == nil else { return nil }
        return text
    }

    static func arguments(modelPath: String, audioByteCount: Int) -> [String]? {
        guard !modelPath.isEmpty, !modelPath.utf8.contains(0), audioByteCount >= 44 else {
            return nil
        }
        let payload = audioByteCount - 44
        // Divide before rounding so even a synthetic Int.max cannot overflow.
        let blocks = payload / 640 + (payload % 640 == 0 ? 0 : 1)
        let positions = min(1500, max(256, blocks + 32))
        return [
            "-m", modelPath, "-l", "ru", "--prompt", "Саманта", "-ac", String(positions),
            "-bs", "1", "-bo", "1", "-nf", "-np", "-nt", "-t", "4", "-f", "-"
        ]
    }

    func start(_ audio: AVAudioPCMBuffer, deadline: TimeInterval, completion: @escaping (String?) -> Void) {
        dispatchPrecondition(condition: .onQueue(.main))
        guard running == nil else { completion(nil); return }
        let process = Process()
        running = process
        let token = Cancellation()
        cancellation = token
        let finish: (String?) -> Void = { [weak self] text in
            DispatchQueue.main.async {
                guard let self, self.running === process else { return }
                self.running = nil
                let shutdown = self.onShutdown
                self.onShutdown = nil
                if !token.cancelled { completion(text) }
                shutdown?()
            }
        }
        control.async { [directory] in
            let model = directory.appendingPathComponent("ggml-small.bin")
            guard FileManager.default.isReadableFile(atPath: model.path),
                  let data = TrialWAV.encode(audio), data.dropFirst(44).contains(where: { $0 != 0 }),
                  ProcessInfo.processInfo.systemUptime < deadline,
                  let arguments = Self.arguments(modelPath: model.path, audioByteCount: data.count) else {
                finish(nil)
                return
            }
            let input = Pipe()
            let output = Pipe()
            let writer = input.fileHandleForWriting
            guard fcntl(writer.fileDescriptor, F_SETNOSIGPIPE, 1) != -1 else {
                finish(nil)
                return
            }
            process.currentDirectoryURL = directory
            process.executableURL = directory.appendingPathComponent("whisper-cli")
            process.environment = [:]
            process.arguments = arguments
            process.standardInput = input
            process.standardOutput = output
            process.standardError = FileHandle.nullDevice
            do {
                guard !token.cancelled, ProcessInfo.processInfo.systemUptime < deadline else {
                    finish(nil)
                    return
                }
                try process.run()
            } catch {
                finish(nil)
                return
            }
            let sent = DispatchGroup()
            sent.enter()
            let state = Transfer()
            DispatchQueue.global().async {
                defer { sent.leave() }
                do {
                    guard !token.cancelled, ProcessInfo.processInfo.systemUptime < deadline else {
                        try writer.close()
                        Self.interrupt(process)
                        return
                    }
                    try writer.write(contentsOf: data)
                    try writer.close()
                    state.complete = true
                } catch {
                    try? writer.close()
                    Self.interrupt(process)
                }
            }
            DispatchQueue.global().async {
                let text = Self.read(output.fileHandleForReading)
                if text == nil { Self.interrupt(process) }
                process.waitUntilExit()
                sent.wait()
                finish(state.complete && process.terminationStatus == 0 && process.terminationReason == .exit ? text : nil)
            }
        }
    }

    // One writer, read only after the transfer group's completion.
    private final class Transfer { var complete = false }

    private static func read(_ handle: FileHandle) -> String? {
        var data = Data()
        do {
            while let chunk = try handle.read(upToCount: 4097 - data.count), !chunk.isEmpty {
                data.append(chunk)
                if data.count > 4096 { return nil }
            }
        } catch { return nil }
        return transcript(data)
    }

    private static func interrupt(_ process: Process) {
        if process.isRunning { kill(process.processIdentifier, SIGKILL) }
    }

    func stop(onExit: (() -> Void)? = nil) {
        dispatchPrecondition(condition: .onQueue(.main))
        guard let process = running else { onExit?(); return }
        if let onExit { onShutdown = onExit }
        cancellation.cancel()
        control.async { Self.interrupt(process) }
    }
}
