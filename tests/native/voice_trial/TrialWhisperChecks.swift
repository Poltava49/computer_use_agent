// Copyright 2026 Computer Use Agent contributors
import AVFoundation
import Darwin
import Foundation

@main
struct TrialWhisperChecks {
    private static let phrase = "Саманта, открой Сафари"
    private enum CheckCase: String {
        case exit, valid, limit256, limit257, overflow, invalid, control, empty
        case cancel, restart, suite
    }
    private enum Stage: String {
        case begin, complete, accepted
        case helperReady = "helper_ready", stopRequested = "stop_requested"
        case cleanupComplete = "cleanup_complete"
    }
    private static let progressStart = ProcessInfo.processInfo.systemUptime
    private static func progress(_ check: CheckCase, _ stage: Stage) {
        let started = progressStart
        let elapsed = ProcessInfo.processInfo.systemUptime - started
        guard elapsed.isFinite, elapsed >= 0, elapsed <= 60 else { return }
        let milliseconds = Int((elapsed * 1000).rounded(.down))
        let line = "whisper_check case=\(check.rawValue) stage=\(stage.rawValue) elapsed_ms=\(milliseconds)\n"
        FileHandle.standardError.write(Data(line.utf8))
    }

    // Re-enter this executable through the temporary whisper-cli symlink.
    private static func helper(_ args: [String]) throws {
        precondition(Array(args.dropFirst(3)) == ["-l", "ru", "--prompt", "Саманта", "-ac", "1500", "-bs", "1", "-bo", "1", "-nf", "-np", "-nt", "-t", "4", "-f", "-"])
        let mode = try String(contentsOfFile: args[2], encoding: .utf8)
        switch mode {
        case "exit":
            // Close stdin before the parent can finish writing a full capture.
            exit(1)
        case "stall":
            try String(getpid()).write(toFile: "ready", atomically: true, encoding: .utf8)
            alarm(15)
            while true { pause() }
        default:
            break
        }
        let audio = FileHandle.standardInput.readDataToEndOfFile()
        precondition(audio.count == 960_044 && audio.starts(with: "RIFF".utf8))
        let output: Data
        switch mode {
        case "valid": output = Data((" " + phrase + "\n").utf8)
        case "256", "257": output = Data(String(repeating: "я", count: Int(mode)!).utf8)
        case "overflow": output = Data(phrase.utf8) + Data(repeating: 32, count: 4097 - phrase.utf8.count)
        case "invalid": output = Data([0xff])
        case "control": output = Data("a\u{0}b".utf8)
        case "empty": output = Data()
        default: fatalError("Unknown fixture")
        }
        FileHandle.standardOutput.write(output)
    }

    private static func waitUntil(_ done: () -> Bool) {
        let deadline = ProcessInfo.processInfo.systemUptime + 10
        while !done() {
            precondition(ProcessInfo.processInfo.systemUptime < deadline, "Helper timeout")
            _ = RunLoop.main.run(mode: .default, before: Date(timeIntervalSinceNow: 0.01))
        }
    }

    static func main() throws {
        let args = CommandLine.arguments
        if args.count > 1 {
            try helper(args)
            return
        }
        progress(.suite, .begin)
        let files = FileManager.default
        let dir = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try files.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? files.removeItem(at: dir) }
        try files.createSymbolicLink(at: dir.appendingPathComponent("whisper-cli"),
                                     withDestinationURL: URL(fileURLWithPath: args[0]).standardizedFileURL)
        let model = dir.appendingPathComponent("ggml-small.bin")
        let format = AVAudioFormat(standardFormatWithSampleRate: 16_000, channels: 1)!
        let audio = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 480_000)!
        audio.frameLength = audio.frameCapacity
        audio.floatChannelData![0].initialize(repeating: 0, count: Int(audio.frameLength))

        audio.floatChannelData![0][0] = 0.5
        let runner = TrialWhisper(directory: dir)
        var replies = [String?]()
        func run(_ mode: String, expected: String?) throws {
            let check = mode == "256" ? CheckCase.limit256 :
                (mode == "257" ? CheckCase.limit257 : CheckCase(rawValue: mode))
            if let check { progress(check, .begin) }
            try mode.write(to: model, atomically: true, encoding: .utf8)
            let previous = replies.count
            runner.start(audio, deadline: ProcessInfo.processInfo.systemUptime + 10) {
                replies.append($0)
            }
            waitUntil { replies.count > previous }
            precondition(replies.count == previous + 1 && replies[previous] == expected, mode)
            if let check { progress(check, .complete) }
        }

        // Exercise the real broken pipe path, even if the caller ignores SIGPIPE.
        let previousHandler = signal(SIGPIPE, SIG_DFL)
        defer { signal(SIGPIPE, previousHandler) }
        try run("exit", expected: nil)
        try run("valid", expected: phrase)
        try run("256", expected: String(repeating: "я", count: 256))
        for mode in ["257", "overflow", "invalid", "control", "empty"] {
            try run(mode, expected: nil)
        }

        progress(.cancel, .begin)
        try "stall".write(to: model, atomically: true, encoding: .utf8)
        let ready = dir.appendingPathComponent("ready")
        runner.start(audio, deadline: ProcessInfo.processInfo.systemUptime + 10) { _ in
            fatalError("Cancelled request delivered a late callback")
        }
        var pid: pid_t = 0
        waitUntil {
            guard let marker = try? String(contentsOf: ready, encoding: .utf8),
                  let child = pid_t(marker), child > 0 else { return false }
            pid = child
            return true
        }
        progress(.cancel, .helperReady)
        progress(.cancel, .stopRequested)
        runner.stop()
        var exits = 0
        runner.stop { exits += 1 }
        waitUntil { exits == 1 && !runner.busy }
        precondition(kill(pid, 0) == -1 && errno == ESRCH)
        progress(.cancel, .cleanupComplete)
        progress(.cancel, .complete)
        // While cleanup is pending, start returns nil synchronously. An accepted
        // new request proves that the previous completion has run on the main queue.
        progress(.restart, .begin)
        try "valid".write(to: model, atomically: true, encoding: .utf8)
        var accepted = false
        var finished = false
        waitUntil {
            var starting = true
            accepted = true
            runner.start(audio, deadline: ProcessInfo.processInfo.systemUptime + 10) { result in
                if starting {
                    precondition(result == nil)
                    accepted = false
                } else {
                    precondition(result == phrase)
                    finished = true
                }
            }
            starting = false
            return accepted
        }
        progress(.restart, .accepted)
        waitUntil { finished }
        progress(.restart, .complete)
        progress(.suite, .complete)
    }
}
